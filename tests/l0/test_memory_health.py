"""记忆系统健康检测与自动迁移（配置版本 / memory.db 结构 / FTS）。"""

from __future__ import annotations

import json
import sqlite3

from src.memory import health
from src.memory.store import MemoryStore


def _paths(tmp_path):
    return {
        "memory_json": str(tmp_path / "memory.json"),
        "memory_db": str(tmp_path / "memory.db"),
        "chroma_dir": str(tmp_path / "chromadb"),
    }


def _write_healthy_memory_json(path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "event_retention_days": 30,
                "dreaming_enabled": False,
                "_version": 1,
            },
            f,
        )


def _healthy_paths(tmp_path):
    paths = _paths(tmp_path)
    _write_healthy_memory_json(paths["memory_json"])
    store = MemoryStore(db_path=paths["memory_db"])
    store.add_event("数据库连接失败")
    store.close()
    return paths


def test_missing_memory_config_is_reported(tmp_path):
    report = health.inspect_memory(_paths(tmp_path))

    codes = [item["code"] for item in report["issues"]]
    assert codes == ["memory_config_missing"]
    assert report["ok"] is False


def test_healthy_memory_system_has_no_issues(tmp_path):
    paths = _healthy_paths(tmp_path)

    report = health.inspect_memory(paths)

    assert report["ok"] is True
    assert report["issues"] == []
    assert report["version"] == 1
    assert report["schema_version"] == 2
    assert report["memory_db"]["events"] == 1
    assert report["memory_db"]["fts_in_sync"] is True


def test_legacy_memory_config_is_migrated(tmp_path):
    paths = _paths(tmp_path)
    with open(paths["memory_json"], "w", encoding="utf-8") as f:
        json.dump(
            {
                "event_retention_days": 30,
                "search_top_k": 8,
                "min_experience_score": 0.4,
                "decay_half_life_days": 90,
            },
            f,
        )

    before = health.inspect_memory(paths)
    assert any(item["code"] == "memory_config_legacy" for item in before["issues"])

    result = health.migrate_memory(paths)
    assert not any("配置迁移失败" in e for e in result["errors"])

    data = json.loads(open(paths["memory_json"], encoding="utf-8").read())
    assert data["event_retention_days"] == 30
    assert data["_version"] == 1
    assert "search_top_k" not in data
    assert "min_experience_score" not in data
    assert "decay_half_life_days" not in data
    assert health.inspect_memory(paths)["config"]["status"] == "ok"


def test_outdated_memory_db_schema_is_migrated(tmp_path):
    paths = _healthy_paths(tmp_path)
    conn = sqlite3.connect(paths["memory_db"])
    with conn:
        conn.execute("UPDATE schema_meta SET value = '1' WHERE key = 'version'")
    conn.close()

    before = health.inspect_memory(paths)
    assert any(item["code"] == "memory_db_schema_outdated" for item in before["issues"])

    result = health.migrate_memory(paths)
    assert not any("记忆库迁移失败" in e for e in result["errors"])
    assert result["memory_db"]["schema_version"] == 2
    assert health.inspect_memory(paths)["memory_db"]["schema_version"] == 2


def test_out_of_sync_event_fts_is_rebuilt(tmp_path):
    paths = _healthy_paths(tmp_path)
    conn = sqlite3.connect(paths["memory_db"])
    with conn:
        conn.execute("DELETE FROM events_fts")
    conn.close()

    before = health.inspect_memory(paths)
    assert any(item["code"] == "memory_fts_out_of_sync" for item in before["issues"])

    result = health.migrate_memory(paths)

    assert result["memory_db"]["rebuilt_fts"] == 1
    assert health.inspect_memory(paths)["memory_db"]["fts_in_sync"] is True


def test_legacy_files_are_reported_without_failing_health(tmp_path):
    paths = _healthy_paths(tmp_path)
    (tmp_path / "events.db").write_text("", encoding="utf-8")
    (tmp_path / "graph.pkl").write_bytes(b"")

    report = health.inspect_memory(paths)

    assert report["ok"] is True
    assert sorted(report["legacy_files"]) == ["events.db", "graph.pkl"]
