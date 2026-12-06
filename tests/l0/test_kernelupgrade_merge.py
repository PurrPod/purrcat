"""KernelUpgrade 合并策略：agentloop / graph 免审批直接合并。"""

from __future__ import annotations

from src.tool.kernelupgrade import merge


def test_graph_merge_bypasses_approval(tmp_path, monkeypatch):
    graph_dir = tmp_path / "graph_workplace" / "wid" / "demo"
    graph_dir.mkdir(parents=True)
    (graph_dir / "graph.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(merge, "AGENT_VM_DIR", str(tmp_path))

    calls = []
    monkeypatch.setattr(
        "src.evolve.graph_request_handle",
        lambda root, name, is_approved: (
            calls.append((root, name, is_approved)) or "graph merged"
        ),
    )
    monkeypatch.setattr(
        merge,
        "submit_request",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("不应进入审批")),
    )

    result = merge.merge_module("graph", "wid/demo")

    assert calls and calls[0][2] is True
    assert "免审批" in result["content"]


def test_agentloop_merge_bypasses_approval(tmp_path, monkeypatch):
    workplace = tmp_path / "agentloop_workplace" / "wid"
    workplace.mkdir(parents=True)
    (workplace / "demo.yaml").write_text("name: demo\n", encoding="utf-8")
    monkeypatch.setattr(merge, "AGENT_VM_DIR", str(tmp_path))

    calls = []
    monkeypatch.setattr(
        "src.evolve.agentloop_request_handle",
        lambda root, name, is_approved: (
            calls.append((root, name, is_approved)) or "agentloop merged"
        ),
    )
    monkeypatch.setattr(
        merge,
        "submit_request",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("不应进入审批")),
    )

    result = merge.merge_module("agentloop", "wid/demo")

    assert calls and calls[0][2] is True
    assert "免审批" in result["content"]


def test_skill_merge_blocked_while_eval_running(monkeypatch):
    """skill-eval 运行中：直接返回合并失败，不进入审批。"""
    monkeypatch.setattr(merge, "is_skill_test_running", lambda wid: True)
    monkeypatch.setattr(
        merge,
        "submit_request",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("不应进入审批")),
    )

    result = merge.merge_module("skill", "wid/demo")

    assert result["metadata"]["type"] == "error"
    assert "skill-eval" in result["content"]


def test_skill_merge_proceeds_when_eval_not_running(tmp_path, monkeypatch):
    """无运行中的 skill-eval：正常进入审批。"""
    skill_dir = tmp_path / "skill_workplace" / "wid" / "demo"
    skill_dir.mkdir(parents=True)
    monkeypatch.setattr(merge, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(merge, "is_skill_test_running", lambda wid: False)
    calls = []
    monkeypatch.setattr(
        merge,
        "submit_request",
        lambda **kwargs: calls.append(kwargs) or {"id": "req-1"},
    )

    result = merge.merge_module("skill", "wid/demo")

    assert calls and calls[0]["request_type"] == "skill_merge"
    assert result["metadata"]["type"] == "text"
