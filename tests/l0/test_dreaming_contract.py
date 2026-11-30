"""SPEC-050：Dreaming 配置、提示词与工具边界（L0）。"""

from datetime import datetime, timedelta

import pytest

from src.memory import dreaming
from src.memory.settings import validate_memory_settings


def test_dreaming_enabled_defaults_false_and_validates_bool():
    assert validate_memory_settings({})["dreaming_enabled"] is False
    assert (
        validate_memory_settings({"dreaming_enabled": True})["dreaming_enabled"] is True
    )
    with pytest.raises(ValueError, match="dreaming_enabled"):
        validate_memory_settings({"dreaming_enabled": "yes"})


def test_dreaming_prompt_injects_full_profiles_and_session_path():
    profiles = [
        {
            "profile_id": "prf_abc",
            "content": "用户喜欢深色主题",
            "remark": "来源于 session_deadbeef",
            "created_at": "2026-11-01T10:00:00",
        }
    ]
    prompt = dreaming.build_dreaming_prompt(profiles, sessions_dir="D:/sessions")

    assert "prf_abc" in prompt
    assert "用户喜欢深色主题" in prompt
    assert "来源于 session_deadbeef" in prompt
    assert "D:/sessions" in prompt
    assert "main.json" in prompt
    assert "content 原句" in prompt


def test_dreaming_caps_huge_tool_output():
    capped = dreaming._cap_tool_result("大" * 20000)

    assert "已截断" in capped
    assert len(capped) < 20000


def test_admin_tool_schemas_are_restricted():
    fs_schema, memo_schema = dreaming._tool_schemas()

    assert fs_schema["function"]["parameters"]["properties"]["action"]["enum"] == [
        "list",
        "read",
        "search",
        "glob",
    ]
    assert memo_schema["function"]["parameters"]["properties"]["action"]["enum"] == [
        "add",
        "update",
        "delete",
    ]


def test_remark_is_only_exposed_to_dreaming_admin():
    from src.tool.memo.schema import MEMO_TOOL_SCHEMA

    assert "remark" not in MEMO_TOOL_SCHEMA["function"]["parameters"]["properties"]
    _, memo_schema = dreaming._tool_schemas()
    assert "remark" in memo_schema["function"]["parameters"]["properties"]


def test_dreaming_due_after_one_day():
    now = datetime(2026, 11, 30, 12, 0, 0)
    assert dreaming._is_due(None, now=now) is True
    assert dreaming._is_due((now - timedelta(hours=23)).isoformat(), now=now) is False
    assert dreaming._is_due((now - timedelta(hours=25)).isoformat(), now=now) is True
