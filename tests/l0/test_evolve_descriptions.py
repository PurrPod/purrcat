"""进化工厂沙盒列表的描述提取（SPEC-020 薄路由拆分后的服务层行为）。"""

from __future__ import annotations

import json

import yaml

from src.evolve.common.templates import goal_summary
from src.evolve.graph.factory import _skeleton
from src.server.api.evolve_service import _workplace_description, scan_workplaces


def _skill(root, name: str, description: str) -> None:
    skill_dir = root / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n正文\n",
        encoding="utf-8",
    )


def test_skill_description_comes_from_frontmatter(tmp_path):
    _skill(tmp_path, "note-taker", "把会议录音整理成结构化纪要")

    desc = _workplace_description("skill", str(tmp_path), "note-taker")

    assert desc == "把会议录音整理成结构化纪要"


def test_graph_description_comes_from_graph_json(tmp_path):
    graph_dir = tmp_path / "pipeline"
    graph_dir.mkdir()
    (graph_dir / "graph.json").write_text(
        json.dumps({"description": "抓取并汇总每日行情"}, ensure_ascii=False),
        encoding="utf-8",
    )

    desc = _workplace_description("graph", str(tmp_path), "pipeline")

    assert desc == "抓取并汇总每日行情"


def test_agentloop_description_comes_from_yaml(tmp_path):
    (tmp_path / "default_worker.yaml").write_text(
        yaml.safe_dump({"description": "单 Agent 后台执行"}, allow_unicode=True),
        encoding="utf-8",
    )

    desc = _workplace_description("agentloop", str(tmp_path), "default_worker")

    assert desc == "单 Agent 后台执行"


def test_missing_description_falls_back_to_goal(tmp_path):
    (tmp_path / "GOAL.md").write_text("# 构建一个天气传感器\n\n细节", encoding="utf-8")

    desc = _workplace_description("sensor", str(tmp_path), "weather")

    assert desc == "构建一个天气传感器"


def test_skill_description_strips_frontmatter_quotes(tmp_path):
    _skill(tmp_path, "note-taker", '"把会议录音整理成结构化纪要"')

    desc = _workplace_description("skill", str(tmp_path), "note-taker")

    assert desc == "把会议录音整理成结构化纪要"


def test_placeholder_skill_description_falls_back_to_trace_goal(tmp_path):
    _skill(tmp_path, "note-taker", "请在此处填写对 note-taker 的描述信息")
    trace = tmp_path / "note-taker" / "evals" / "trace_to_skill.json"
    trace.parent.mkdir(parents=True)
    trace.write_text(
        json.dumps({"goal": "做一个会议纪要技能"}, ensure_ascii=False),
        encoding="utf-8",
    )

    desc = _workplace_description("skill", str(tmp_path), "note-taker")

    assert desc == "做一个会议纪要技能"


def test_goal_template_header_is_skipped(tmp_path):
    (tmp_path / "GOAL.md").write_text(
        "# 🎯 Build Goal\n\n做一个 MCP 网关\n", encoding="utf-8"
    )

    desc = _workplace_description("mcp", str(tmp_path), "gateway")

    assert desc == "做一个 MCP 网关"


def test_goal_summary_uses_first_nonempty_line():
    assert goal_summary("\n  抓取每日行情 \n细节", "兜底") == "抓取每日行情"
    assert goal_summary("", "兜底") == "兜底"


def test_graph_skeleton_uses_goal_as_description():
    assert _skeleton("pipeline", "抓取每日行情")["description"] == "抓取每日行情"


def _mcp(root, name: str, description: str) -> None:
    mcp_dir = root / name
    (mcp_dir / "tools").mkdir(parents=True)
    (mcp_dir / "mcp_config.json").write_text(
        json.dumps(
            {"mcpServers": {name: {"command": "uv", "description": description}}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_mcp_description_comes_from_config(tmp_path):
    _mcp(tmp_path, "math-solver", "数学求解器：解方程、符号运算与矩阵计算")

    desc = _workplace_description("mcp", str(tmp_path), "math-solver")

    assert desc == "数学求解器：解方程、符号运算与矩阵计算"


def test_scan_mcp_uses_config_dir_not_guide(tmp_path, monkeypatch):
    from src.server.api import evolve_service

    monkeypatch.setattr(evolve_service, "AGENT_VM_DIR", str(tmp_path))
    workplace = tmp_path / "mcp_workplace" / "a25f1"
    (workplace / "guide").mkdir(parents=True)
    (workplace / "guide" / "guide.md").write_text("指南", encoding="utf-8")
    (workplace / "iteration-1").mkdir()
    _mcp(workplace, "math-solver", "数学求解器")

    items = scan_workplaces("mcp")

    assert [item["name"] for item in items] == ["math-solver"]
    assert items[0]["description"] == "数学求解器"


def test_scan_mcp_recognizes_legacy_config(tmp_path, monkeypatch):
    """旧沙盒用 mcp_server_config.json，也应出现在插件管理列表里。"""
    from src.server.api import evolve_service

    monkeypatch.setattr(evolve_service, "AGENT_VM_DIR", str(tmp_path))
    workplace = tmp_path / "mcp_workplace" / "1e342"
    legacy = workplace / "calculator"
    legacy.mkdir(parents=True)
    (legacy / "app.py").write_text(
        "from mcp.server import MCPServer\n", encoding="utf-8"
    )
    (legacy / "server.py").write_text(
        "from app import mcp\nmcp.run()\n", encoding="utf-8"
    )
    (legacy / "mcp_server_config.json").write_text(
        json.dumps({"command": "uv", "args": ["run", "server.py"]}), encoding="utf-8"
    )
    (workplace / "guide").mkdir()
    (workplace / "guide" / "SKILL.md").write_text("指南", encoding="utf-8")

    items = scan_workplaces("mcp")

    assert [item["name"] for item in items] == ["calculator"]
