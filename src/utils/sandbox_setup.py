"""
沙盒镜像自动检测与获取（仅支持 Docker，已移除 Podman）
启动时检查：
  1. docker CLI 是否存在
  2. docker daemon 是否运行
  3. my_agent_env:latest 镜像是否存在
缺则后台线程先探测各源延迟，再按快慢依次拉取（自定义源优先，失败自动换源）
都不行 → 打印引导，不阻塞、不崩溃
"""

import subprocess
import threading
import time

from src.utils._proc import run_stream

SANDBOX_IMAGE_TAG = "my_agent_env:latest"
IMAGE_TAG = "purrcat-sandbox:light"

# 默认拉取源：未配置自定义源时先探测延迟再排序；探测失败的源仍作为兜底依次尝试。
# Docker Hub 只有配置了镜像加速器的用户能吃到（加速器不代理 ghcr）。
SANDBOX_IMAGE_SOURCES = [
    f"ghcr.io/purrpod/{IMAGE_TAG}",
    f"docker.io/sukice/{IMAGE_TAG}",
]
DOCKER_NOT_FOUND_HINT = (
    "[Warn][Sandbox] Docker not found; sandbox Bash execution is unavailable.\n"
    "    Install: https://docs.docker.com/get-docker/\n"
    "    Windows: Docker Desktop with WSL2, then reboot."
)
DOCKER_DAEMON_HINT = (
    "[Warn][Sandbox] Docker CLI found but daemon is not running.\n"
    "    Start Docker Desktop / dockerd and retry."
)

_sandbox_lock = threading.Lock()
_sandbox_running = threading.Event()


def docker_cmd() -> str | None:
    """返回解析后的 docker 命令绝对路径，找不到返回 None"""
    import shutil

    return shutil.which("docker")


def check_docker_running(docker: str) -> bool:
    try:
        result = subprocess.run(
            [docker, "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return result.returncode == 0
    except Exception:
        return False


def check_image_exists(docker: str, tag: str) -> bool:
    try:
        result = subprocess.run(
            [docker, "image", "inspect", tag],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0
    except Exception:
        return False


def _custom_sources() -> list:
    """settings.json 的 sandbox_registry：registry 主机前缀（如 ghcr.m.daocloud.io）。

    镜像仍遵循 ghcr 的仓库布局，必须保留 ``purrpod`` 命名空间。
    """
    try:
        from src.utils.config import get_global_settings

        value = (
            str(get_global_settings().get("sandbox_registry") or "").strip().rstrip("/")
        )
    except Exception:
        return []
    return [f"{value}/purrpod/{IMAGE_TAG}"] if value else []


_PROBE_ACCEPT = (
    "application/vnd.oci.image.index.v1+json, "
    "application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)


def _split_image(image: str) -> tuple[str, str, str]:
    """拆分 image 为 (registry host, repository, tag)。"""
    host, _, rest = image.partition("/")
    repo, sep, tag = rest.rpartition(":")
    if not sep or "/" in tag:
        repo, tag = rest, "latest"
    if host in ("docker.io", "index.docker.io"):
        host = "registry-1.docker.io"
    return host, repo, tag


def _parse_auth_challenge(value: str | None) -> dict:
    """解析 WWW-Authenticate 里的 Bearer 参数（realm / service / scope）。"""
    prefix = "bearer "
    if not value or not value.lower().startswith(prefix):
        return {}
    params = {}
    for part in value[len(prefix) :].split(","):
        key, sep, raw = part.strip().partition("=")
        if sep:
            params[key.strip().lower()] = raw.strip().strip('"')
    return params


def _request_anonymous_token(challenge: dict, repo: str, timeout: float) -> str | None:
    """向 registry 的匿名 token 端点换取拉取令牌；失败返回 None。"""
    from curl_cffi import requests

    realm = challenge.get("realm")
    if not realm:
        return None
    params = {"scope": challenge.get("scope") or f"repository:{repo}:pull"}
    if challenge.get("service"):
        params["service"] = challenge["service"]
    try:
        resp = requests.get(realm, params=params, impersonate="chrome", timeout=timeout)
        try:
            if resp.status_code >= 400:
                return None
            data = resp.json()
        finally:
            resp.close()
    except Exception:
        return None
    return data.get("token") or data.get("access_token")


def _get_manifest_json(url: str, timeout: float, token: str | None = None):
    """读取 manifest；返回 (状态码, JSON, 认证挑战头)。"""
    from curl_cffi import requests

    headers = {"Accept": _PROBE_ACCEPT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.get(url, headers=headers, impersonate="chrome", timeout=timeout)
    try:
        status = resp.status_code
        challenge = None
        if status in (401, 403):
            response_headers = getattr(resp, "headers", None) or {}
            challenge = response_headers.get(
                "www-authenticate"
            ) or response_headers.get("WWW-Authenticate")
        data = resp.json() if status < 400 else None
        return status, data, challenge
    finally:
        resp.close()


def probe_image_source(image: str, timeout: float = 3.0) -> float | None:
    """探测镜像源能否真正拉取：清单可读且 layer blob 首段可下载才视为可用。"""
    from curl_cffi import requests

    host, repo, tag = _split_image(image)
    base = f"https://{host}/v2/{repo}"
    started = time.monotonic()
    try:
        token = None
        status, data, challenge = _get_manifest_json(f"{base}/manifests/{tag}", timeout)
        if status in (401, 403):
            # ghcr.io / Docker Hub 对公开仓库先返回 401，需用匿名 token 换取读权限；
            # 换不到 token（私有或不存在）不能当作可用源。
            token = _request_anonymous_token(
                _parse_auth_challenge(challenge), repo, timeout
            )
            if not token:
                return None
            status, data, _ = _get_manifest_json(
                f"{base}/manifests/{tag}", timeout, token
            )
        if status >= 400 or not data:
            return None

        if "manifests" in data:
            digest = None
            for item in data["manifests"]:
                platform = item.get("platform") or {}
                if platform.get("architecture") == "amd64":
                    digest = item.get("digest")
                    break
            if not digest:
                return None
            status, data, _ = _get_manifest_json(
                f"{base}/manifests/{digest}", timeout, token
            )
            if status >= 400 or not data:
                return None

        layers = data.get("layers") or []
        if not layers:
            return None
        # 清单能读到不代表 blob 能拉：部分镜像站会出现清单 200、层数据超时
        headers = {"Range": "bytes=0-1023"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        blob = requests.get(
            f"{base}/blobs/{layers[0]['digest']}",
            headers=headers,
            impersonate="chrome",
            timeout=timeout,
            stream=True,
        )
        try:
            if blob.status_code >= 400:
                return None
            if not next(blob.iter_content(1), b""):
                return None
            return time.monotonic() - started
        finally:
            blob.close()
    except Exception:
        return None


def rank_image_sources(sources, probe=None) -> list:
    """按探测耗时排序；探测失败的源保留在末尾，仍参与后续拉取尝试。"""
    probe = probe or probe_image_source
    reachable = []
    unreachable = []
    for image in sources:
        latency = probe(image)
        if latency is None:
            unreachable.append(image)
        else:
            reachable.append((latency, image))
    reachable.sort(key=lambda item: item[0])
    return [image for _, image in reachable] + unreachable


def _candidate_sources() -> list:
    """自定义源保持最前，其余默认源按网络探测延迟排序。"""
    custom = _custom_sources()
    rest = [image for image in SANDBOX_IMAGE_SOURCES if image not in custom]
    return custom + rank_image_sources(rest)


def _run_and_log(cmd: list, log, timeout: float | None = None) -> int:
    """执行 docker 命令，输出逐行交给 log；返回退出码（超时/异常返回 -1）"""
    return run_stream(cmd, log, timeout)


def pull_sandbox_image(docker: str, log=print, timeout: float | None = None) -> bool:
    """按候选源顺序拉取沙盒镜像并 retag 为 SANDBOX_IMAGE_TAG；全部失败返回 False"""
    sources = _candidate_sources()
    for i, image in enumerate(sources, 1):
        log(f"[*] 拉取沙盒镜像（{i}/{len(sources)}）: {image}")
        code = _run_and_log([docker, "pull", image], log, timeout)
        if code != 0:
            log(f"[!] {image} 拉取失败，尝试下一个源...")
            continue
        code = _run_and_log([docker, "tag", image, SANDBOX_IMAGE_TAG], log, 60)
        if code == 0:
            return True
        log("[!] 镜像打标签失败")
    return False


def ensure_sandbox_image() -> None:
    """
    启动时检查 Docker + 沙盒镜像。
    - 无 Docker：打印引导，返回（不报错、不阻塞）
    - 有 Docker 但无镜像：后台线程多源拉取
    - 有 Docker 且有镜像：直接跳过
    """
    docker = docker_cmd()

    # 1) 连 docker CLI 都没有 — 静默引导用户安装
    if not docker:
        print("")
        print(DOCKER_NOT_FOUND_HINT)
        print("")
        return

    # 2) daemon 未启动
    if not check_docker_running(docker):
        print("")
        print(DOCKER_DAEMON_HINT)
        print("")
        return

    # 3) 镜像已存在，跳过
    if check_image_exists(docker, SANDBOX_IMAGE_TAG):
        return

    if _sandbox_running.is_set():
        return

    with _sandbox_lock:
        if _sandbox_running.is_set():
            return
        _sandbox_running.set()

    def _do_pull():
        try:
            print(
                "[Info][Sandbox] Sandbox image not found; pulling from multiple sources in background ..."
            )
            print("    First download may take a few minutes depending on network.")
            ok = pull_sandbox_image(docker)
            if ok:
                print(f"[Info][Sandbox] Sandbox image ready: {SANDBOX_IMAGE_TAG}")
            else:
                print("[Error][Sandbox] All image sources failed.")
                print(
                    "    Set a custom source in Settings > Deploy > Registry and retry, "
                    "or pull any source manually and run: "
                    "docker tag <image> my_agent_env:latest"
                )
        except Exception as e:
            print(f"[Error][Sandbox] Sandbox image pull failed: {e}")
        finally:
            _sandbox_running.clear()

    threading.Thread(target=_do_pull, daemon=True).start()
