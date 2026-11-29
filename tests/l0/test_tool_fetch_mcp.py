"""Fetch(source='mcp') 的结构化返回：服务器列表 / 工具列表 / 工具 Schema。"""

from __future__ import annotations

import json

import src.tool.fetch.fetch as fetch_mod
from src.tool.fetch.fetch import Fetch

SCHEMAS = [
    {"function": {"name": "click", "description": "Clicks an element"}},
    {
        "function": {
            "name": "fill",
            "description": "Type text into an input",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "要填入的文字"}
                },
                "required": ["text"],
            },
        }
    },
]


def test_mcp_without_server_returns_structured_server_list(monkeypatch):
    """不传 server_name 时返回可枚举的服务器列表，而不是 Python 字典字面量。"""
    monkeypatch.setattr(
        "src.tool.callmcp.session_manager.load_configs",
        lambda: {"alpha": {}, "beta": {}},
    )

    payload = json.loads(Fetch("mcp")["content"])

    assert payload["mode"] == "servers"
    assert payload["servers"] == ["alpha", "beta"]
    assert payload["hint"]


def test_mcp_tool_list_is_structured(monkeypatch):
    """只列工具时不带 parameters，前端按名称 / 描述渲染。"""
    monkeypatch.setattr(
        fetch_mod, "fetch_mcp_tools", lambda n, t: (list(SCHEMAS), None)
    )

    payload = json.loads(Fetch("mcp", serve_name="chrome")["content"])

    assert payload["mode"] == "tools"
    assert payload["server"] == "chrome"
    assert payload["tools"] == [
        {"name": "click", "description": "Clicks an element"},
        {"name": "fill", "description": "Type text into an input"},
    ]


def test_mcp_tool_schema_includes_parameters(monkeypatch):
    """指定 tool_names 时附带完整 parameters，供前端展开参数表。"""
    monkeypatch.setattr(fetch_mod, "fetch_mcp_tools", lambda n, t: ([SCHEMAS[1]], None))

    payload = json.loads(
        Fetch("mcp", serve_name="chrome", tool_names=["fill"])["content"]
    )

    assert payload["mode"] == "schemas"
    tool = payload["tools"][0]
    assert tool["name"] == "fill"
    assert tool["parameters"]["required"] == ["text"]
    assert tool["parameters"]["properties"]["text"]["type"] == "string"
