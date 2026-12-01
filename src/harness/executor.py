"""Task 派发单元（executor）解析。

executor 既可以是 graph（worker-team，多 Agent 协作），也可以是 agentloop
（worker，单 Agent）。后者在内存中合成为固定结构的单节点图，不写入 GRAPHS_DIR。
"""

from __future__ import annotations

import json
import os

import yaml

from src.utils import config
from src.utils.paradigm_api import (
    BUILTIN_WORKER_NAME,
    MODE_MAIN,
    MODE_WORKER,
    normalize_enable,
    paradigm_enable,
    paradigm_is_worker,
)

DEFAULT_WORKER_NAME = BUILTIN_WORKER_NAME
WORKER_KIND_WORKER = "worker"
WORKER_KIND_TEAM = "worker-team"
MODES = (MODE_MAIN, MODE_WORKER)
FALLBACK_MODEL = "openai:deepseek-v4-flash"

WORKER_PROMPT_DESCRIPTION = (
    "任务简报：必须自包含，写清目标与验收要点；如已写 Spec，可附上其绝对路径（可选）"
)


class ExecutorError(ValueError):
    """executor 无法解析时抛出，消息直接面向调用方展示。"""


def _graphs_dir() -> str:
    return config.GRAPHS_DIR


def _paradigms_dir() -> str:
    return config.PARADIGMS_DIR


def _graph_file(name: str) -> str:
    return os.path.join(_graphs_dir(), name, "graph.json")


def _paradigm_file(name: str) -> str:
    return os.path.join(_paradigms_dir(), f"{name}.yaml")


def _task_models() -> dict:
    try:
        from src.utils.config import get_model_config

        models = get_model_config().get("task", {})
    except Exception:
        models = {}
    return models if isinstance(models, dict) else {}


def _default_task_model(models: dict | None = None) -> str:
    """task 段默认模型：优先取配了有效 key 的第一项，否则取第一项。"""
    models = _task_models() if models is None else models
    for name, info in models.items():
        keys = (info or {}).get("api_keys") or [(info or {}).get("api_key")]
        if any(key and str(key).strip() for key in keys):
            return name
    return next(iter(models), "") or FALLBACK_MODEL


def _read_graph(name: str) -> dict | None:
    path = _graph_file(name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_paradigm(name: str) -> tuple[dict, str] | None:
    path = _paradigm_file(name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        data = yaml.safe_load(text) or {}
    except (OSError, ValueError, yaml.YAMLError):
        return None
    return (data if isinstance(data, dict) else {}), text


def _graph_schema(data: dict) -> dict:
    schema = data.get("global_schema", {})
    if schema:
        return schema
    return {
        key: {"required": True, "description": value}
        for key, value in data.get("required_inputs", {}).items()
    }


def _worker_schema() -> dict:
    return {
        "prompt": {
            "type": "string",
            "required": True,
            "description": WORKER_PROMPT_DESCRIPTION,
        }
    }


def _worker_graph_payload(name: str, text: str, data: dict, core: str) -> dict:
    """合成 worker 图：输入 → 卡片 → 范式文本 → agent_loop → 输出。"""
    return {
        "version": "2.0",
        "name": name,
        "description": data.get("description")
        or f"{name}（AgentLoop Worker，后台单 Agent 执行）",
        "core": core,
        "global_schema": _worker_schema(),
        "nodes": [
            {
                "id": "nd_worker_input",
                "type": "task_input",
                "name": "全局输入",
                "position": [-500, 100],
                "config": {"global_vars": [{"name": "prompt", "required": True}]},
            },
            {
                "id": "nd_worker_card",
                "type": "message_card_builder",
                "name": "任务简报",
                "position": [40, 0],
                "config": {},
            },
            {
                "id": "nd_worker_spec",
                "type": "string",
                "name": f"AgentLoop-{name}",
                "position": [360, -240],
                "config": {"value": text},
            },
            {
                "id": "nd_worker_agent",
                "type": "agent_loop",
                "name": f"Agent-{name}",
                "position": [700, 0],
                "config": {},
            },
            {
                "id": "nd_worker_out",
                "type": "task_output",
                "name": "全局输出",
                "position": [1020, 0],
                "config": {"target_vars": [{"name": "reply"}]},
            },
        ],
        "edges": [
            {
                "source": "nd_worker_input",
                "target": "nd_worker_card",
                "sourceHandle": "prompt",
                "targetHandle": "content",
            },
            {
                "source": "nd_worker_card",
                "target": "nd_worker_agent",
                "sourceHandle": "message_list",
                "targetHandle": "messages",
            },
            {
                "source": "nd_worker_spec",
                "target": "nd_worker_agent",
                "sourceHandle": "text",
                "targetHandle": "agentloop",
            },
            {
                "source": "nd_worker_agent",
                "target": "nd_worker_out",
                "sourceHandle": "summary",
                "targetHandle": "reply",
            },
        ],
    }


def list_workers() -> list:
    """合并 graph 与 enable 含 worker 的 agentloop，供任务面板与 list_workers。"""
    items = []
    graphs_dir = _graphs_dir()
    if os.path.isdir(graphs_dir):
        for entry in sorted(os.listdir(graphs_dir)):
            if not os.path.isdir(os.path.join(graphs_dir, entry)):
                continue
            data = _read_graph(entry)
            if data is None:
                continue
            items.append(
                {
                    "kind": WORKER_KIND_TEAM,
                    "name": data.get("name", entry),
                    "description": data.get("description", ""),
                    "model": data.get("core", ""),
                    "schema": _graph_schema(data),
                }
            )

    paradigms_dir = _paradigms_dir()
    if os.path.isdir(paradigms_dir):
        for entry in sorted(os.listdir(paradigms_dir)):
            if not entry.endswith(".yaml"):
                continue
            name = entry[: -len(".yaml")]
            loaded = _read_paradigm(name)
            if loaded is None:
                continue
            data, _text = loaded
            if not paradigm_is_worker(data):
                continue
            items.append(
                {
                    "kind": WORKER_KIND_WORKER,
                    "name": name,
                    "description": data.get("description", ""),
                    "model": data.get("model", "") or _default_task_model(),
                    "schema": _worker_schema(),
                }
            )
    return items


def _available_hint() -> str:
    names = [f"{item['name']}（{item['kind']}）" for item in list_workers()]
    return "、".join(names) or "（空）"


def _resolve_worker(name: str) -> dict:
    loaded = _read_paradigm(name)
    if loaded is None or not paradigm_is_worker(loaded[0]):
        raise ExecutorError(
            f"agentloop '{name}' 不存在或未开启 worker（enable 不含 worker）。"
            f"可用 executor：{_available_hint()}"
        )
    data, text = loaded
    models = _task_models()
    model = str(data.get("model") or "").strip()
    if model:
        if models and model not in models:
            raise ExecutorError(
                f"agentloop '{name}' 指定的模型 '{model}' 不在 task 段模型清单中。"
            )
        core = model
    else:
        core = _default_task_model(models)
    return {
        "kind": WORKER_KIND_WORKER,
        "name": name,
        "graph": _worker_graph_payload(name, text, data, core),
        "core": core,
        "schema": _worker_schema(),
    }


def _resolve_team(name: str) -> dict:
    data = _read_graph(name)
    if data is None:
        raise ExecutorError(
            f"graph '{name}' 不存在。可用 executor：{_available_hint()}"
        )
    return {
        "kind": WORKER_KIND_TEAM,
        "name": name,
        "graph": data,
        "core": data.get("core") or _default_task_model(),
        "schema": _graph_schema(data),
    }


def resolve_executor(
    executor: str | None = None, worker_kind: str | None = None
) -> dict:
    """把 executor 名解析成 {kind, name, graph, core, schema}。

    - worker_kind 显式给出时按类查找；
    - 缺省时按同名归属推断，两类都存在则报错要求指定。
    """
    name = str(executor or DEFAULT_WORKER_NAME).strip()
    kind = str(worker_kind or "").strip() or None
    if kind and kind not in (WORKER_KIND_WORKER, WORKER_KIND_TEAM):
        raise ExecutorError(
            f"未知的 worker_kind: '{kind}'，可选 worker / worker-team。"
        )

    loaded = _read_paradigm(name)
    has_worker = loaded is not None and paradigm_is_worker(loaded[0])
    has_team = _read_graph(name) is not None

    if kind == WORKER_KIND_WORKER:
        return _resolve_worker(name)
    if kind == WORKER_KIND_TEAM:
        return _resolve_team(name)

    if has_worker and has_team:
        raise ExecutorError(
            f"executor '{name}' 同时存在 agentloop 与 graph，请指定 worker_kind："
            f"worker（agentloop）或 worker-team（graph）。"
        )
    if has_worker:
        return _resolve_worker(name)
    if has_team:
        return _resolve_team(name)
    raise ExecutorError(f"未知 executor '{name}'。可用 executor：{_available_hint()}")


__all__ = [
    "DEFAULT_WORKER_NAME",
    "ExecutorError",
    "MODES",
    "MODE_MAIN",
    "MODE_WORKER",
    "WORKER_KIND_TEAM",
    "WORKER_KIND_WORKER",
    "list_workers",
    "normalize_enable",
    "paradigm_enable",
    "resolve_executor",
]
