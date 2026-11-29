"""会话目录、分支文件命名与 JSON 序列化（纯函数）。"""

from __future__ import annotations

import json
import os
from typing import Any

from src.utils._fs import write_json_atomic as _write_json_atomic

MAIN_BRANCH = "main"
META_FILENAME = "meta.json"
MEMO_FILENAME = "memo.json"
PLAN_FILENAME = "plan.md"
ARCHIVE_DIRNAME = "archives"


def is_session_id(value) -> bool:
    return bool(value) and str(value).startswith("session_")


def session_dir(sessions_dir: str, session_id: str) -> str:
    return os.path.join(sessions_dir, session_id)


def meta_path(sessions_dir: str, session_id: str) -> str:
    return os.path.join(session_dir(sessions_dir, session_id), META_FILENAME)


def branch_filename(branch_id: str) -> str:
    return "main.json" if branch_id == MAIN_BRANCH else f"sub_{branch_id}.json"


def branch_path(sessions_dir: str, session_id: str, branch_id: str) -> str:
    return os.path.join(
        session_dir(sessions_dir, session_id), branch_filename(branch_id)
    )


def plan_path(sessions_dir: str, session_id: str, filename: str = PLAN_FILENAME) -> str:
    return os.path.join(session_dir(sessions_dir, session_id), filename)


def memo_path(sessions_dir: str) -> str:
    return os.path.join(sessions_dir, MEMO_FILENAME)


def archive_dir(sessions_dir: str, session_id: str) -> str:
    return os.path.join(session_dir(sessions_dir, session_id), ARCHIVE_DIRNAME)


def compose_display_history(
    archives: list[dict], current_history: list[dict]
) -> list[dict]:
    """把压缩归档、压缩标记与当前窗口拼成前端展示用的完整历史。"""
    rows: list[dict] = []
    for entry in archives or []:
        for message in (entry or {}).get("history") or []:
            if message and message.get("role") != "system":
                rows.append(message)
        rows.append(
            {
                "role": "event",
                "event": "context.compacted",
                "content": "压缩了上下文",
                "reason": (entry or {}).get("reason") or "auto",
                "archived_at": (entry or {}).get("archived_at") or "",
            }
        )
    for message in current_history or []:
        if message and message.get("role") != "system":
            rows.append(message)
    return rows


def filter_session_index(data: dict) -> dict:
    """过滤掉非 session_ 前缀的异常数据（如 requests 空文件夹）。"""
    return {k: v for k, v in data.items() if str(k).startswith("session_")}


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, payload: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def write_json_atomic(path: str, payload: Any) -> None:
    _write_json_atomic(path, payload)
