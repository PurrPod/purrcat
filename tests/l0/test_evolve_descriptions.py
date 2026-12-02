"""进化工厂沙盒列表的描述提取（SPEC-020 薄路由拆分后的服务层行为）。"""

from __future__ import annotations

import json

import yaml

from src.evolve.common.templates import goal_summary
from src.evolve.graph.factory import _skeleton
from src.server.api.evolve_service import _workplace_description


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
