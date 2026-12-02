"""技能/MCP 注入：info 只给描述与工具名，full 给 SKILL.md 全文与工具详情。"""

from __future__ import annotations

import json

import src.tool.callmcp.schema_manager as schema_manager
import src.utils.skill_helper as skill_helper
from src.agent.hook_handler import HookHandler
from src.evolve.agentloop.validator import validate_agentloop_doc


def _handler() -> HookHandler:
    return HookHandler(config_dict={"hooks": {}})


def _write_skill(root, name: str, description: str, body: str) -> None:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )


def _fake_schemas():
    return [
        {
            "server": "chrome-devtools",
            "function": {
                "name": "click",
                "description": "Clicks on the provided element",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "server": "chrome-devtools",
            "function": {
                "name": "take_screenshot",
                "description": "Take a screenshot of the page",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "server": "other",
            "function": {
                "name": "hidden_tool",
                "description": "not requested",
                "parameters": {},
            },
        },
    ]


def test_skill_info_defaults_to_description_only(tmp_path, monkeypatch):
    _write_skill(tmp_path, "purrcat-genui", "GenUI 卡片技能", "BODY-MARKER")
    monkeypatch.setattr(skill_helper, "SKILL_DIR", str(tmp_path))

    result = _handler()._skill_info({"skills": ["purrcat-genui"]})

    assert result["success"] is True
    assert "GenUI 卡片技能" in result["inject_prompt"]
    assert "BODY-MARKER" not in result["inject_prompt"]


def test_skill_info_full_injects_whole_skill_markdown(tmp_path, monkeypatch):
    _write_skill(tmp_path, "purrcat-genui", "GenUI 卡片技能", "BODY-MARKER")
    monkeypatch.setattr(skill_helper, "SKILL_DIR", str(tmp_path))

    result = _handler()._skill_info({"skills": ["purrcat-genui"], "type": "full"})

    assert result["success"] is True
    assert "BODY-MARKER" in result["inject_prompt"]
    assert "description: GenUI 卡片技能" in result["inject_prompt"]


def test_mcp_info_info_lists_tool_names_only(monkeypatch):
    monkeypatch.setattr(schema_manager, "load_cached_schemas", _fake_schemas)

    result = _handler()._mcp_info({"mcp_servers": ["chrome-devtools"], "type": "info"})

    assert result["success"] is True
    assert "click" in result["inject_prompt"]
    assert "take_screenshot" in result["inject_prompt"]
    assert "hidden_tool" not in result["inject_prompt"]
    assert "Clicks on" not in result["inject_prompt"]


def test_mcp_info_full_injects_descriptions_and_parameters(monkeypatch):
    monkeypatch.setattr(schema_manager, "load_cached_schemas", _fake_schemas)

    result = _handler()._mcp_info({"mcp_servers": ["chrome-devtools"], "type": "full"})

    assert result["success"] is True
    assert "Clicks on the provided element" in result["inject_prompt"]
    assert json.dumps({"type": "object", "properties": {}}) in result["inject_prompt"]


def test_mcp_info_missing_server_is_silent_without_failed_prompt(monkeypatch):
    monkeypatch.setattr(schema_manager, "load_cached_schemas", _fake_schemas)

    result = _handler()._mcp_info({"mcp_servers": ["missing"]})

    assert result["success"] is False
    assert result["inject_prompt"] == ""


def test_validator_accepts_mcp_info_and_rejects_unknown_type():
    ok = validate_agentloop_doc(
        {
            "name": "x",
            "hooks": {
                "on_build_system_prompt": [
                    {"mcp_info": {"mcp_servers": ["chrome-devtools"], "type": "info"}}
                ]
            },
        }
    )
    assert ok["ok"] is True

    bad = validate_agentloop_doc(
        {
            "name": "x",
            "hooks": {
                "on_build_system_prompt": [
                    {"skill_info": {"skills": ["x"], "type": "everything"}}
                ]
            },
        }
    )
    assert bad["ok"] is False
