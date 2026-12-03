"""MCP Schema 缓存：缺失/损坏时不得在调用线程同步拉取（启动路径会卡死）。"""

from __future__ import annotations

from src.tool.callmcp import schema_manager


def test_load_cached_schemas_missing_cache_returns_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(
        schema_manager, "MCP_SCHEMA_CACHE_FILE", str(tmp_path / "missing.jsonl")
    )
    started = []
    monkeypatch.setattr(
        schema_manager, "_start_background_refresh", lambda: started.append(True)
    )

    assert schema_manager.load_cached_schemas() == []
    assert started == [True]


def test_load_cached_schemas_reads_jsonl(monkeypatch, tmp_path):
    cache = tmp_path / "schemas.jsonl"
    cache.write_text(
        '{"server": "demo", "function": {"name": "ping"}}\n', encoding="utf-8"
    )
    monkeypatch.setattr(schema_manager, "MCP_SCHEMA_CACHE_FILE", str(cache))

    schemas = schema_manager.load_cached_schemas()

    assert schemas[0]["server"] == "demo"
    assert schemas[0]["function"]["name"] == "ping"


def test_load_cached_schemas_corrupt_cache_returns_empty(monkeypatch, tmp_path):
    cache = tmp_path / "schemas.jsonl"
    cache.write_text("not-json", encoding="utf-8")
    monkeypatch.setattr(schema_manager, "MCP_SCHEMA_CACHE_FILE", str(cache))
    started = []
    monkeypatch.setattr(
        schema_manager, "_start_background_refresh", lambda: started.append(True)
    )

    assert schema_manager.load_cached_schemas() == []
    assert started == [True]
