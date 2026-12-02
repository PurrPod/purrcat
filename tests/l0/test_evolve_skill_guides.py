"""Sensor / MCP 工厂把开发手册拷进沙盒 guide/（SPEC-055）。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.evolve.agentloop import factory as agentloop_factory
from src.evolve.graph import factory as graph_factory
from src.evolve.mcp import factory as mcp_factory
from src.evolve.sensor import factory as sensor_factory

SENSOR_REFS = ("protocol", "config", "testing", "research")
MCP_REFS = ("architecture", "testing", "config", "mcp-apps")
AGENTLOOP_REFS = ("runtime", "stages", "validation")
GRAPH_REFS = ("schema", "wiring", "validation")

SKILL_ROOT = Path(__file__).resolve().parents[2] / "src" / "evolve"


def test_sensor_create_ships_skill_into_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(sensor_factory, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(sensor_factory, "SENSOR_EXTENSION_DIR", str(tmp_path / "ext"))
    monkeypatch.setattr("src.utils.config.get_sensor_config", lambda: {})

    note, workplace_id = sensor_factory.sensor_factory_init(
        "demo", is_upgrade=False, goal="演示目标"
    )

    root = tmp_path / "sensor_workplace" / workplace_id
    plugin_dir = root / "demo"
    assert (plugin_dir / "demo.py").is_file()
    assert (plugin_dir / "sensor_config.json").is_file()
    assert (root / "evals" / "gateway_probe.py").is_file()

    assert "演示目标" in (root / "GOAL.md").read_text(encoding="utf-8")

    guide = root / "guide"
    skill_md = (guide / "SKILL.md").read_text(encoding="utf-8")
    assert "references/protocol.md" in skill_md
    for name in SENSOR_REFS:
        assert (guide / "references" / f"{name}.md").is_file()

    assert "guide" in note and "SKILL.md" in note
    assert "GUIDE.md" not in note


def test_mcp_create_ships_skill_into_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_factory, "AGENT_VM_DIR", str(tmp_path))

    note, workplace_id = mcp_factory.mcp_improve_init("demo", goal="演示目标")

    root = tmp_path / "mcp_workplace" / workplace_id
    mcp_dir = root / "demo"
    assert (mcp_dir / "server.py").is_file()
    assert (mcp_dir / "scripts" / "evaluation.py").is_file()
    assert (mcp_dir / "evals" / "evals.json").is_file()
    config = json.loads((mcp_dir / "mcp_config.json").read_text(encoding="utf-8"))
    assert "description" in config["mcpServers"]["demo"]

    assert "演示目标" in (root / "GOAL.md").read_text(encoding="utf-8")

    guide = root / "guide"
    skill_md = (guide / "SKILL.md").read_text(encoding="utf-8")
    assert "references/architecture.md" in skill_md
    for name in MCP_REFS:
        assert (guide / "references" / f"{name}.md").is_file()
    assert (guide / "templates" / "evaluation.py").is_file()
    assert (guide / "templates" / "evals.json").is_file()

    app_py = (mcp_dir / "app.py").read_text(encoding="utf-8")
    assert "MCPServer" in app_py
    assert "FastMCP" not in app_py

    eval_py = (mcp_dir / "scripts" / "evaluation.py").read_text(encoding="utf-8")
    assert "Client(mcp)" in eval_py
    assert "_tool_manager." not in eval_py

    setup_ps1 = (mcp_dir / "setup.ps1").read_text(encoding="utf-8-sig")
    assert ">=3.11" in setup_ps1
    assert "mcp[cli]>=2" in setup_ps1
    assert "mcp[cli]<2" not in setup_ps1

    assert "2026-07-28" in skill_md
    assert "MCPServer" in skill_md

    assert "guide" in note and "SKILL.md" in note
    assert "GUIDE.md" not in note


def test_mcp_merge_keeps_description(tmp_path):
    """SPEC-062：合并只收敛启动字段，但保留 Agent 填写的 description。"""
    target = str(tmp_path / "mcps" / "demo")
    merged = mcp_factory._merged_server_config(
        {
            "command": "uv",
            "args": ["run", "--directory", ".", "server.py"],
            "env": {"TOKEN": ""},
            "description": "  查询实时天气  ",
            "unexpected": "drop-me",
        },
        target,
    )

    assert merged["description"] == "查询实时天气"
    assert merged["args"] == ["run", "--directory", target, "server.py"]
    assert merged["env"] == {"TOKEN": ""}
    assert "unexpected" not in merged

    empty = mcp_factory._merged_server_config({"command": "uv"}, target)
    assert "description" not in empty


def test_mcp_upgrade_refreshes_skill_guide(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_factory, "AGENT_VM_DIR", str(tmp_path / "vm"))
    monkeypatch.setattr(mcp_factory, "DATA_ROOT", str(tmp_path / "data"))
    source = tmp_path / "data" / "mcps" / "demo"
    source.mkdir(parents=True)
    (source / "server.py").write_text("print('demo')\n", encoding="utf-8")

    note, workplace_id = mcp_factory.mcp_upgrade_init("demo", goal="升级目标")

    root = tmp_path / "vm" / "mcp_workplace" / workplace_id
    assert (root / "demo" / "server.py").is_file()
    assert (root / "guide" / "SKILL.md").is_file()
    assert "SKILL.md" in note


def test_agentloop_create_ships_skill_into_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(agentloop_factory, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(agentloop_factory, "PARADIGMS_DIR", str(tmp_path / "paradigms"))

    note, workplace_id = agentloop_factory.agentloop_factory_init(
        "demo", is_upgrade=False, goal="演示目标"
    )

    root = tmp_path / "agentloop_workplace" / workplace_id
    assert (root / "demo.yaml").is_file()
    assert (root / "evals" / "validate.py").is_file()
    assert "演示目标" in (root / "GOAL.md").read_text(encoding="utf-8")

    guide = root / "guide"
    skill_md = (guide / "SKILL.md").read_text(encoding="utf-8")
    assert "references/stages.md" in skill_md
    for name in AGENTLOOP_REFS:
        assert (guide / "references" / f"{name}.md").is_file()

    assert "guide" in note and "SKILL.md" in note
    assert "GUIDE.md" not in note


def test_agentloop_factory_rejects_default(tmp_path, monkeypatch):
    """SPEC-066：default 由系统维护，进化工厂不能创建/升级/合并。"""
    monkeypatch.setattr(agentloop_factory, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(agentloop_factory, "PARADIGMS_DIR", str(tmp_path / "paradigms"))

    note, workplace_id = agentloop_factory.agentloop_factory_init(
        "default", is_upgrade=False
    )
    assert workplace_id == ""
    assert "系统维护" in note

    merged = agentloop_factory.agentloop_request_handle(str(tmp_path), "default", True)
    assert "系统维护" in merged


def test_graph_create_ships_skill_into_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_factory, "AGENT_VM_DIR", str(tmp_path))
    monkeypatch.setattr(graph_factory, "GRAPHS_DIR", str(tmp_path / "graphs"))

    note, workplace_id = graph_factory.graph_factory_init(
        "demo", is_upgrade=False, goal="演示目标"
    )

    root = tmp_path / "graph_workplace" / workplace_id
    graph_dir = root / "demo"
    assert (graph_dir / "graph.json").is_file()
    assert (graph_dir / "evals" / "validate.py").is_file()
    assert "演示目标" in (root / "GOAL.md").read_text(encoding="utf-8")

    guide = root / "guide"
    skill_md = (guide / "SKILL.md").read_text(encoding="utf-8")
    assert "references/schema.md" in skill_md
    for name in GRAPH_REFS:
        assert (guide / "references" / f"{name}.md").is_file()

    assert "guide" in note and "SKILL.md" in note
    assert "GUIDE.md" not in note


def test_skill_index_points_to_existing_references():
    for kind in ("sensor", "mcp", "agentloop", "graph"):
        skill_dir = SKILL_ROOT / kind / "skill"
        text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        refs = set(re.findall(r"references/([a-z0-9_-]+\.md)", text))
        assert refs, f"{kind} SKILL.md 缺少 references 索引"
        for name in refs:
            assert (skill_dir / "references" / name).is_file(), f"{kind}/{name} 不存在"
