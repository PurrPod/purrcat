"""executor 契约静态校验（SPEC-057 AC-8、AC-9、AC-10）。"""

from __future__ import annotations

import ast

from src.tool.task.schema import TASK_TOOL_SCHEMA


def _task_schema() -> dict:
    return TASK_TOOL_SCHEMA["function"]["parameters"]


def test_task_tool_exposes_executor_contract():
    params = _task_schema()["properties"]

    assert "executor" in params
    assert "worker_kind" in params
    assert "graph_name" not in params
    assert set(params["worker_kind"]["enum"]) == {"worker", "worker-team"}

    action = params["action"]
    assert "list_workers" in action["enum"]
    assert "list_graphs" not in action["enum"]


def test_run_task_request_uses_executor_fields():
    from src.server.api.task import RunTaskRequest

    fields = RunTaskRequest.model_fields

    assert "executor" in fields
    assert "worker_kind" in fields
    assert "graph_name" not in fields


def test_task_creation_sites_do_not_pass_graph_name(repo_root):
    for rel in (
        "src/server/api/task.py",
        "src/tool/task/task_operations.py",
        "src/server/acp/dispatch.py",
        "src/evolve/skill/runner.py",
    ):
        tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            if name != "Task":
                continue
            keywords = {kw.arg for kw in node.keywords}
            assert "graph_name" not in keywords, f"{rel}:{node.lineno} 仍传 graph_name"
            assert "executor" in keywords, f"{rel}:{node.lineno} 未传 executor"
