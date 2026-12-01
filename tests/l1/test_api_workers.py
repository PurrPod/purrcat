"""executor 派发的 HTTP 契约（SPEC-057 AC-8、AC-10）。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.harness.enums import TaskState


def _client(router) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_workers_endpoint_merges_both_kinds(monkeypatch):
    from src.server.api import workers

    monkeypatch.setattr(
        workers,
        "list_workers",
        lambda: [
            {
                "kind": "worker",
                "name": "helper",
                "description": "",
                "model": "",
                "schema": {},
            },
            {
                "kind": "worker-team",
                "name": "team",
                "description": "",
                "model": "",
                "schema": {},
            },
        ],
    )

    response = _client(workers.router).get("/api/workers")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == ["helper", "team"]


def test_run_task_accepts_executor_and_worker_kind(monkeypatch):
    from src.server.api import task

    captured = {}

    class _FakeTask:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.task_id = "t1"
            self.state = TaskState.READY
            self.init_error = None

        async def run(self):
            return {"status": "success"}

    monkeypatch.setattr(task, "Task", _FakeTask)

    response = _client(task.router).post(
        "/api/tasks/run",
        json={
            "task_name": "demo",
            "executor": "helper",
            "worker_kind": "worker",
            "inputs": {"prompt": "do it"},
            "plugin_id": "builtin-note",
        },
    )

    assert response.status_code == 200
    assert captured["executor"] == "helper"
    assert captured["worker_kind"] == "worker"
    assert captured["source"] == "ui:builtin-note"
