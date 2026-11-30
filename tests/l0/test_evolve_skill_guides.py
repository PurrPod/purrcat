"""Sensor / MCP 工厂把开发手册拷进沙盒 guide/（SPEC-055）。"""

from __future__ import annotations

import re
from pathlib import Path

from src.evolve.agentloop import factory as agentloop_factory
from src.evolve.graph import factory as graph_factory
from src.evolve.mcp import factory as mcp_factory
from src.evolve.sensor import factory as sensor_factory

SENSOR_REFS = ("protocol", "config", "testing", "research")
MCP_REFS = ("architecture", "testing", "config")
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

    assert "演示目标" in (root / "GOAL.md").read_text(encoding="utf-8")

    guide = root / "guide"
    skill_md = (guide / "SKILL.md").read_text(encoding="utf-8")
    assert "references/architecture.md" in skill_md
    for name in MCP_REFS:
        assert (guide / "references" / f"{name}.md").is_file()
    assert (guide / "templates" / "evaluation.py").is_file()
    assert (guide / "templates" / "evals.json").is_file()

    assert "guide" in note and "SKILL.md" in note
    assert "GUIDE.md" not in note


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
