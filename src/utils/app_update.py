"""应用版本读取与 GitHub Releases 更新检测。"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib import error, request

DEFAULT_REPO = "PurrPod/purrcat"
CACHE_TTL_SECONDS = 600

_cache: dict[str, Any] = {"at": 0.0, "repo": "", "data": None}


def get_app_version() -> str:
    """优先使用桌面壳注入的版本，源码运行时回退到根 package.json。"""
    env = os.environ.get("PURRCAT_APP_VERSION", "").strip()
    if env:
        return env
    package_json = Path(__file__).resolve().parents[2] / "package.json"
    try:
        data = json.loads(package_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "0.0.0"
    return str(data.get("version") or "0.0.0")


def parse_version(text: str) -> tuple[int, int, int]:
    """解析 v1.2.3 / 1.2 / 1.2.3-beta 为可比较的数值三元组。"""
    raw = str(text or "").strip()
    if raw[:1] in ("v", "V"):
        raw = raw[1:]
    core = re.split(r"[-+]", raw, maxsplit=1)[0]
    parts: list[int] = []
    for chunk in core.split("."):
        match = re.match(r"\d+", chunk)
        parts.append(int(match.group()) if match else 0)
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def _fetch_latest_release(repo: str, timeout: float = 8.0) -> tuple[dict | None, str]:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "PurrCat-Update-Check",
    }
    token = os.environ.get("PURRCAT_GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = request.Request(url, headers=headers)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return (payload if isinstance(payload, dict) else None), ""
    except error.HTTPError as exc:
        if exc.code == 404:
            return None, "not_found"
        if exc.code in (403, 429):
            return None, "rate_limited"
        return None, f"http_{exc.code}"
    except (error.URLError, OSError, ValueError):
        return None, "network"


def check_update(force: bool = False) -> dict[str, Any]:
    """查询最新发行版；结果缓存 10 分钟，force=True 时忽略缓存。"""
    current = get_app_version()
    repo = os.environ.get("PURRCAT_GITHUB_REPO", DEFAULT_REPO).strip() or DEFAULT_REPO
    now = time.time()
    cached = _cache.get("data")
    if (
        not force
        and cached
        and _cache.get("repo") == repo
        and now - float(_cache.get("at") or 0) < CACHE_TTL_SECONDS
    ):
        return {**cached, "current": current, "cached": True}

    release, err = _fetch_latest_release(repo)
    result: dict[str, Any] = {
        "current": current,
        "repo": repo,
        "checked_at": int(now),
        "has_update": False,
        "latest": "",
        "tag": "",
        "name": "",
        "notes": "",
        "release_url": f"https://github.com/{repo}/releases",
        "published_at": "",
        "cached": False,
    }
    if err or release is None:
        result["error"] = err or "not_found"
        return result

    tag = str(release.get("tag_name") or release.get("name") or "")
    result.update(
        {
            "has_update": is_newer(tag, current),
            "latest": tag.lstrip("vV"),
            "tag": tag,
            "name": str(release.get("name") or ""),
            "notes": str(release.get("body") or "")[:8000],
            "release_url": str(
                release.get("html_url") or f"https://github.com/{repo}/releases"
            ),
            "published_at": str(release.get("published_at") or ""),
            "prerelease": bool(release.get("prerelease")),
        }
    )
    _cache.update({"at": now, "repo": repo, "data": dict(result)})
    return result
