"""Skill 沙盒来源元数据：evals/trace_to_skill.json（SPEC-060）。

构建目标（原 GOAL.md）与 trace2skill 的会话 Token 快照合并存放在技能目录的
evals/ 下，随技能合并一起进入正式库。
"""

import os
from typing import Optional

from src.evolve.common.report import load_json, now_iso, write_json

TRACE_FILENAME = "trace_to_skill.json"


def trace_file(skill_dir: str) -> str:
    return os.path.join(skill_dir, "evals", TRACE_FILENAME)


def write_goal(skill_dir: str, goal: str) -> None:
    """写入/更新构建目标；空目标不覆盖已有值。"""
    path = trace_file(skill_dir)
    data = load_json(path) or {}
    data.setdefault("skill_name", os.path.basename(skill_dir))
    data.setdefault("source", "skill_factory")
    data.setdefault("session_id", "")
    data.setdefault("recorded_at", now_iso())
    if goal:
        data["goal"] = goal
    else:
        data.setdefault("goal", "")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, data)


def merge_trace(skill_dir: str, values: dict) -> dict:
    """把 Token 快照合并进 trace_to_skill.json，保留已有构建目标。"""
    path = trace_file(skill_dir)
    data = load_json(path) or {}
    data.setdefault("skill_name", os.path.basename(skill_dir))
    data.setdefault("goal", "")
    data.update(values)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, data)
    return data


def find_skill_dir(workplace_root: str) -> Optional[str]:
    """在技能工作区里找到含 SKILL.md 的技能目录。"""
    if not os.path.isdir(workplace_root):
        return None
    for item in sorted(os.listdir(workplace_root)):
        candidate = os.path.join(workplace_root, item)
        if os.path.isdir(candidate) and os.path.isfile(
            os.path.join(candidate, "SKILL.md")
        ):
            return candidate
    return None


def read_goal(workplace_root: str) -> str:
    """读取工作区技能目录 trace_to_skill.json 里的首个有效目标行。"""
    skill_dir = find_skill_dir(workplace_root)
    if not skill_dir:
        return ""
    data = load_json(trace_file(skill_dir)) or {}
    for line in str(data.get("goal") or "").splitlines():
        text = line.strip()
        if text:
            return text[:200]
    return ""
