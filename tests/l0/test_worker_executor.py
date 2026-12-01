"""executor 解析与 worker 合成图（SPEC-057 AC-1 ~ AC-5、AC-9）。"""

from __future__ import annotations

import json

import pytest

from src.harness import executor as executor_mod
from src.harness.executor import (
    DEFAULT_WORKER_NAME,
    MODE_MAIN,
    MODE_WORKER,
    ExecutorError,
    list_workers,
    normalize_enable,
    resolve_executor,
)


def _write_graph(root, name: str, payload: dict) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "graph.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def _write_yaml(root, name: str, text: str) -> None:
    (root / f"{name}.yaml").write_text(text, encoding="utf-8")


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    graphs = tmp_path / "graph"
    paradigms = tmp_path / "paradigms"
    graphs.mkdir()
    paradigms.mkdir()
    monkeypatch.setattr("src.utils.config.GRAPHS_DIR", str(graphs))
    monkeypatch.setattr("src.utils.config.PARADIGMS_DIR", str(paradigms))
    monkeypatch.setattr(
        "src.utils.config.get_model_config",
        lambda: {
            "task": {
                "openai:task-default": {"api_keys": ["k"]},
                "openai:worker-special": {"api_keys": ["k"]},
            }
        },
    )
    return graphs, paradigms


def test_normalize_enable_defaults_to_main_and_accepts_list():
    assert normalize_enable(None) == [MODE_MAIN]
    assert normalize_enable("") == [MODE_MAIN]
    assert normalize_enable(MODE_WORKER) == [MODE_WORKER]
    assert normalize_enable([MODE_MAIN, MODE_WORKER]) == [MODE_MAIN, MODE_WORKER]
    # 非法值被忽略；全非法时回落 main
    assert normalize_enable(["nope"]) == [MODE_MAIN]


def test_list_workers_merges_both_kinds_and_filters_main(dirs):
    graphs, paradigms = dirs
    _write_graph(
        graphs,
        "team_one",
        {
            "name": "team_one",
            "description": "多 Agent 协作",
            "global_schema": {"prompt": {"type": "string", "required": True}},
        },
    )
    _write_yaml(
        paradigms,
        "helper",
        "name: helper\ndescription: 单 Agent Worker\nenable: worker\n",
    )
    _write_yaml(paradigms, "chatty", "name: chatty\nenable: main\n")
    _write_yaml(paradigms, "plain", "name: plain\n")

    workers = list_workers()

    assert {item["name"] for item in workers} == {"team_one", "helper"}
    by_name = {item["name"]: item for item in workers}
    assert by_name["team_one"]["kind"] == "worker-team"
    assert by_name["helper"]["kind"] == "worker"
    assert by_name["helper"]["schema"] == {
        "prompt": {
            "type": "string",
            "required": True,
            "description": by_name["helper"]["schema"]["prompt"]["description"],
        }
    }
    assert "label" not in by_name["helper"]


def test_resolve_worker_builds_fixed_synthetic_graph(dirs):
    graphs, paradigms = dirs
    text = "name: helper\ndescription: 端到端 Worker\nenable: worker\n"
    _write_yaml(paradigms, "helper", text)

    resolved = resolve_executor("helper")

    assert resolved["kind"] == "worker"
    assert resolved["core"] == "openai:task-default"
    graph = resolved["graph"]
    assert graph["name"] == "helper"
    assert list(graph["global_schema"]) == ["prompt"]
    assert graph["global_schema"]["prompt"]["required"] is True

    nodes = {node["id"]: node for node in graph["nodes"]}
    assert list(nodes) == [
        "nd_worker_input",
        "nd_worker_card",
        "nd_worker_spec",
        "nd_worker_agent",
        "nd_worker_out",
    ]
    assert nodes["nd_worker_input"]["type"] == "task_input"
    assert nodes["nd_worker_card"]["type"] == "message_card_builder"
    assert nodes["nd_worker_spec"]["type"] == "string"
    assert nodes["nd_worker_spec"]["config"]["value"] == text
    assert nodes["nd_worker_agent"]["type"] == "agent_loop"
    assert nodes["nd_worker_out"]["type"] == "task_output"
    assert nodes["nd_worker_out"]["config"]["target_vars"] == [{"name": "reply"}]

    edges = {
        (edge["source"], edge["sourceHandle"], edge["target"], edge["targetHandle"])
        for edge in graph["edges"]
    }
    assert edges == {
        ("nd_worker_input", "prompt", "nd_worker_card", "content"),
        ("nd_worker_card", "message_list", "nd_worker_agent", "messages"),
        ("nd_worker_spec", "text", "nd_worker_agent", "agentloop"),
        ("nd_worker_agent", "summary", "nd_worker_out", "reply"),
    }


def test_resolve_worker_does_not_write_graphs_dir(dirs):
    graphs, paradigms = dirs
    _write_yaml(paradigms, "helper", "name: helper\nenable: worker\n")

    resolve_executor("helper")

    assert list(graphs.iterdir()) == []


def test_resolve_worker_team_reads_graph_file_unchanged(dirs):
    graphs, paradigms = dirs
    payload = {
        "name": "team_one",
        "global_schema": {"prompt": {"type": "string", "required": True}},
        "nodes": [],
        "edges": [],
    }
    _write_graph(graphs, "team_one", payload)

    resolved = resolve_executor("team_one")

    assert resolved["kind"] == "worker-team"
    assert resolved["graph"] == payload
    assert resolved["core"] == payload.get("core", "openai:task-default")


def test_resolve_rejects_agentloop_without_worker_enable(dirs):
    graphs, paradigms = dirs
    _write_yaml(paradigms, "chatty", "name: chatty\nenable: main\n")

    with pytest.raises(ExecutorError) as exc:
        resolve_executor("chatty")

    assert "chatty" in str(exc.value)


def test_resolve_unknown_lists_available(dirs):
    graphs, paradigms = dirs
    _write_yaml(paradigms, "helper", "name: helper\nenable: worker\n")

    with pytest.raises(ExecutorError) as exc:
        resolve_executor("missing")

    assert "missing" in str(exc.value)
    assert "helper" in str(exc.value)


def test_resolve_ambiguous_name_requires_kind(dirs):
    graphs, paradigms = dirs
    _write_graph(graphs, "same", {"name": "same", "nodes": [], "edges": []})
    _write_yaml(paradigms, "same", "name: same\nenable: worker\n")

    with pytest.raises(ExecutorError) as exc:
        resolve_executor("same")

    assert "worker_kind" in str(exc.value)

    assert resolve_executor("same", "worker")["kind"] == "worker"
    assert resolve_executor("same", "worker-team")["kind"] == "worker-team"


def test_worker_model_override_and_missing_model_error(dirs):
    graphs, paradigms = dirs
    _write_yaml(
        paradigms,
        "special",
        "name: special\nenable: worker\nmodel: openai:worker-special\n",
    )
    _write_yaml(
        paradigms,
        "broken",
        "name: broken\nenable: worker\nmodel: openai:missing\n",
    )

    assert resolve_executor("special")["core"] == "openai:worker-special"

    with pytest.raises(ExecutorError) as exc:
        resolve_executor("broken")
    assert "openai:missing" in str(exc.value)


def test_default_worker_is_used_when_executor_omitted(dirs):
    graphs, paradigms = dirs
    _write_yaml(
        paradigms,
        DEFAULT_WORKER_NAME,
        f"name: {DEFAULT_WORKER_NAME}\nenable: worker\n",
    )

    assert resolve_executor(None)["name"] == DEFAULT_WORKER_NAME
    assert executor_mod.DEFAULT_WORKER_NAME == DEFAULT_WORKER_NAME
