"""worker 任务从 meta 快照恢复并重建节点（SPEC-057 AC-6、AC-10）。"""

from __future__ import annotations

import json
import threading

from src.harness.enums import NodeState, TaskState
from src.harness.process import Task

WORKER_GRAPH = {
    "version": "2.0",
    "name": "default_worker",
    "core": "openai:task-default",
    "global_schema": {
        "prompt": {"type": "string", "required": True, "description": "任务简报"}
    },
    "nodes": [
        {
            "id": "nd_worker_input",
            "type": "task_input",
            "config": {"global_vars": [{"name": "prompt", "required": True}]},
        }
    ],
    "edges": [],
}


def _bare_task(tmp_path) -> Task:
    task = Task.__new__(Task)
    task.task_id = "t1"
    task.task_name = "worker"
    task.checkpoint_dir = str(tmp_path)
    task.state = TaskState.READY
    task.create_time = "2026-01-01 00:00:00"
    task.source = "system"
    task.inputs = {"prompt": "do it"}
    task.outputs = {}
    task.graph = {}
    task.node_state = {}
    task.output_port_states = {}
    task.node_memory = {}
    task.node_types = {}
    task.node_list = {}
    task.running_tasks = {}
    task.total_tokens = 0
    task.execution_time = 0.0
    task.started_at = None
    task.finished_at = None
    task._lock = threading.Lock()
    task._io_lock = threading.Lock()
    task._killed = False
    task._loop = None
    task.init_error = None
    task.executor = "default_worker"
    task.worker_kind = "worker"
    return task


def _write_checkpoint(tmp_path, meta: dict, state: dict) -> None:
    (tmp_path / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_path / "state.json").write_text(
        json.dumps(state, ensure_ascii=False), encoding="utf-8"
    )


def test_reload_rebuilds_nodes_from_worker_snapshot_and_keeps_state(tmp_path):
    task = _bare_task(tmp_path)
    _write_checkpoint(
        tmp_path,
        {
            "task_id": "t1",
            "name": "worker",
            "executor": "default_worker",
            "worker_kind": "worker",
            "core": "openai:task-default",
            "inputs": {"prompt": "do it"},
            "graph": WORKER_GRAPH,
        },
        {"state": "interrupted", "node_state": {"nd_worker_input": "completed"}},
    )

    task.reload()

    assert task.executor == "default_worker"
    assert task.worker_kind == "worker"
    assert task.graph == WORKER_GRAPH
    assert set(task.node_list) == {"nd_worker_input"}
    assert task.node_types["nd_worker_input"] == "task_input"
    assert task.node_state["nd_worker_input"] == NodeState.COMPLETED


def test_reload_maps_legacy_graph_name_to_worker_team(tmp_path):
    task = _bare_task(tmp_path)
    _write_checkpoint(
        tmp_path,
        {
            "task_id": "t1",
            "name": "worker",
            "graph_name": "skill_eval",
            "graph": {"nodes": [], "edges": []},
        },
        {"state": "completed"},
    )

    task.reload()

    assert task.executor == "skill_eval"
    assert task.worker_kind == "worker-team"


def test_load_checkpoint_falls_back_for_legacy_core(tmp_path, monkeypatch):
    """旧任务快照里的 core 不是有效模型 id 时，回退默认模型而不是报错。"""
    monkeypatch.setattr("src.harness.process.DATA_DIR", str(tmp_path))
    monkeypatch.setattr("src.utils.config.GRAPHS_DIR", str(tmp_path / "empty-graphs"))
    monkeypatch.setattr("src.utils.config.PARADIGMS_DIR", str(tmp_path / "empty"))
    monkeypatch.setattr(
        "src.utils.config.get_model_config",
        lambda: {
            "main": "m_default",
            "models": [
                {
                    "id": "m_default",
                    "model": "deepseek-flash",
                    "api_keys": ["k"],
                    "base_url": "https://api.deepseek.com",
                }
            ],
        },
    )
    created = []

    class _DummyModel:
        def __init__(self, model_id):
            created.append(model_id)

    monkeypatch.setattr("src.harness.process.Model", _DummyModel)

    task_dir = tmp_path / "worker_t1"
    task_dir.mkdir()
    _write_checkpoint(
        task_dir,
        {
            "task_id": "t1",
            "name": "worker",
            "executor": "default_worker",
            "worker_kind": "worker",
            "core": "openai:deepseek-v4-flash",
            "inputs": {"prompt": "do it"},
            "graph": WORKER_GRAPH,
        },
        {"state": "interrupted", "node_state": {"nd_worker_input": "ready"}},
    )

    task = Task.load_checkpoint(str(task_dir))

    assert task is not None
    assert task.core == "m_default"
    assert created and created[0] == "m_default"


def test_load_checkpoint_uses_snapshot_without_graphs_dir(tmp_path, monkeypatch):
    """worker 任务不依赖 GRAPHS_DIR 文件存在，重启后仍能重建节点。"""
    monkeypatch.setattr("src.harness.process.DATA_DIR", str(tmp_path))
    monkeypatch.setattr("src.utils.config.GRAPHS_DIR", str(tmp_path / "empty-graphs"))
    monkeypatch.setattr("src.utils.config.PARADIGMS_DIR", str(tmp_path / "empty"))

    class _DummyModel:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr("src.harness.process.Model", _DummyModel)

    task_dir = tmp_path / "worker_t1"
    task_dir.mkdir()
    _write_checkpoint(
        task_dir,
        {
            "task_id": "t1",
            "name": "worker",
            "executor": "default_worker",
            "worker_kind": "worker",
            "core": "openai:task-default",
            "inputs": {"prompt": "do it"},
            "graph": WORKER_GRAPH,
        },
        {"state": "interrupted", "node_state": {"nd_worker_input": "ready"}},
    )

    task = Task.load_checkpoint(str(task_dir))

    assert task is not None
    assert task.init_error is None
    assert set(task.node_list) == {"nd_worker_input"}
