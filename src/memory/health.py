"""记忆系统健康检测与自动迁移。

覆盖三类对象：

- ``~/.purrcat/memory.json``：配置版本 / 废弃字段 / 缺失字段
- ``memory.db``：结构版本、必需表、事件 FTS 行数一致性
- Chroma 向量库：``events`` collection 是否齐全、向量是否由当前模型生成

启动时由 ``run_startup_check()`` 调用：先只读检测，有问题就自动迁移（改写前
备份），迁移后仍有未修复问题时只打印日志；也可以调用接口手动查看或触发迁移。
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

from src.memory import config as memory_config
from src.memory.purrmemo.core.index_version import read_index_version

MEMORY_SCHEMA_VERSION = 2

_EVENT_TABLES = ("events", "events_fts", "profiles", "index_outbox", "schema_meta")
_LEGACY_FILES = ("events.db", "experiences.db", "graph.pkl")


# ==========================================
# 路径与只读连接
# ==========================================


def _default_paths() -> Dict[str, Any]:
    from src.memory.settings import MEMORY_CONFIG_PATH

    return {
        "memory_json": MEMORY_CONFIG_PATH,
        "memory_db": memory_config.MEMORY_DB_PATH,
        "chroma_dir": memory_config.CHROMADB_PERSIST_DIRECTORY,
    }


def _paths(overrides: Dict[str, Any] | None) -> Dict[str, Any]:
    result = _default_paths()
    if overrides:
        result.update(overrides)
    return result


def _open_ro(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _tables(conn: sqlite3.Connection) -> set:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
    ).fetchall()
    return {row[0] for row in rows}


def _count(conn: sqlite3.Connection, table: str) -> int:
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.Error:
        return 0


def _schema_version(conn: sqlite3.Connection) -> int | None:
    try:
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'version'"
        ).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return None


# ==========================================
# 只读检测
# ==========================================


def _inspect_memory_db(path: str) -> Dict[str, Any]:
    info = {
        "path": path,
        "exists": os.path.exists(path),
        "schema_version": None,
        "missing_tables": [],
        "events": 0,
        "fts_events": 0,
        "profiles": 0,
        "fts_in_sync": True,
    }
    if not info["exists"]:
        return info
    conn = _open_ro(path)
    try:
        tables = _tables(conn)
        info["missing_tables"] = [t for t in _EVENT_TABLES if t not in tables]
        info["schema_version"] = _schema_version(conn)
        if "events" in tables:
            info["events"] = _count(conn, "events")
        if "events_fts" in tables:
            info["fts_events"] = _count(conn, "events_fts")
        if "profiles" in tables:
            info["profiles"] = _count(conn, "profiles")
        info["fts_in_sync"] = info["events"] == info["fts_events"]
    except sqlite3.Error as e:
        info["error"] = str(e)
    finally:
        conn.close()
    return info


def _inspect_chroma(directory: str) -> Dict[str, Any]:
    path = os.path.join(directory, "chroma.sqlite3")
    info = {
        "path": path,
        "exists": os.path.exists(path),
        "collections": [],
        "missing": [],
        "readable": True,
    }
    if not info["exists"]:
        return info
    expected = [memory_config.CHROMADB_EVENTS_COLLECTION_NAME]
    conn = _open_ro(path)
    try:
        info["collections"] = [
            row[0] for row in conn.execute("SELECT name FROM collections").fetchall()
        ]
        info["missing"] = [name for name in expected if name not in info["collections"]]
    except sqlite3.Error:
        # 旧版 Chroma 表结构可能不同，读不到时不误报
        info["readable"] = False
    finally:
        conn.close()
    return info


def _inspect_memory_config(path: str) -> Dict[str, Any]:
    from src.memory.settings import DEFAULTS, DEFAULT_KEYS, DEPRECATED_KEYS
    from src.utils.config_migration import ConfigSpec, inspect_config

    spec = ConfigSpec(
        "memory",
        path,
        lambda: dict(DEFAULTS),
        deprecated=DEPRECATED_KEYS,
        required=DEFAULT_KEYS,
    )
    return inspect_config(spec)


def _legacy_files(path: str) -> List[str]:
    directory = os.path.dirname(path)
    return [
        name for name in _LEGACY_FILES if os.path.exists(os.path.join(directory, name))
    ]


def inspect_memory(paths: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """只读检测记忆系统；返回各文件状态与问题清单。"""
    p = _paths(paths)
    config = _inspect_memory_config(p["memory_json"])
    database = _inspect_memory_db(p["memory_db"])
    chroma = _inspect_chroma(p["chroma_dir"])
    index_version = read_index_version(
        p["chroma_dir"], memory_config.CHROMADB_EVENTS_COLLECTION_NAME
    )

    issues: List[Dict[str, Any]] = []

    def add(code: str, message: str, file: str, level: str = "warn") -> None:
        issues.append({"code": code, "level": level, "file": file, "message": message})

    cfg_status = config["status"]
    if cfg_status in ("missing", "corrupt", "invalid", "legacy", "outdated"):
        add(f"memory_config_{cfg_status}", _config_message(config), config["path"])
    elif cfg_status == "newer":
        add(
            "memory_config_newer",
            f"memory.json 版本 {config['version']} 高于当前程序（{config['latest']}），已保留不改写",
            config["path"],
        )

    if database["exists"]:
        if database.get("error"):
            add(
                "memory_db_unreadable",
                f"memory.db 无法读取：{database['error']}",
                database["path"],
                "error",
            )
        else:
            if database["missing_tables"]:
                add(
                    "memory_db_schema_incomplete",
                    "memory.db 缺少表：" + ", ".join(database["missing_tables"]),
                    database["path"],
                )
            if (database["schema_version"] or 0) < MEMORY_SCHEMA_VERSION:
                add(
                    "memory_db_schema_outdated",
                    f"memory.db 结构版本 {database['schema_version']}，需升级到 {MEMORY_SCHEMA_VERSION}",
                    database["path"],
                )
            if not database["fts_in_sync"]:
                add(
                    "memory_fts_out_of_sync",
                    f"事件全文索引与主表行数不一致（{database['fts_events']}/{database['events']}），需重建",
                    database["path"],
                )

    if chroma["exists"] and chroma["readable"] and chroma["missing"]:
        add(
            "chroma_collections_missing",
            "向量库缺少 collection：" + ", ".join(chroma["missing"]),
            chroma["path"],
        )

    if index_version["needs_rebuild"]:
        models = ", ".join(index_version["models"]) or "无模型标记"
        add(
            "vector_index_stale",
            f"向量库由旧嵌入模型生成（{models}），当前模型为 "
            f"{index_version['model_name']}，需重建向量库",
            index_version["path"],
        )

    return {
        "version": config["version"],
        "latest_version": config["latest"],
        "schema_version": database["schema_version"],
        "latest_schema_version": MEMORY_SCHEMA_VERSION,
        "config": config,
        "memory_db": database,
        "chroma": chroma,
        "index_version": index_version,
        "legacy_files": _legacy_files(p["memory_db"]),
        "issues": issues,
        "ok": not issues,
    }


def _config_message(entry: Dict[str, Any]) -> str:
    status = entry["status"]
    if status == "missing":
        return "memory.json 缺失，将自动生成默认配置"
    if status == "corrupt":
        return "memory.json 已损坏，将备份后重建"
    if status == "invalid":
        return "memory.json 顶层不是 JSON 对象，将备份后重建"
    if status == "legacy":
        return "memory.json 为旧版本（无版本号），将自动迁移"
    return f"memory.json 需要更新（版本 {entry['version']} → {entry['latest']}）"


# ==========================================
# 自动迁移
# ==========================================


def _rebuild_fts(
    conn: sqlite3.Connection, table: str, fts_table: str, id_col: str, fts_col: str
) -> int:
    """主表与 FTS 行数不一致时按主表重建，返回重建条数。"""
    from src.memory.purrmemo.core.filters import tokenize_for_fts

    rows = conn.execute(f"SELECT {id_col}, content FROM {table}").fetchall()
    current = _count(conn, fts_table)
    if len(rows) == current:
        return 0
    with conn:
        conn.execute(f"DELETE FROM {fts_table}")
        for row in rows:
            conn.execute(
                f"INSERT INTO {fts_table} ({id_col}, {fts_col}) VALUES (?, ?)",
                (row[0], tokenize_for_fts(row[1] or "")),
            )
    return len(rows)


def _ensure_memory_db(path: str) -> Dict[str, Any]:
    from src.memory.store import MemoryStore

    store = MemoryStore(db_path=path)
    try:
        with store.conn:
            rebuilt = _rebuild_fts(
                store.conn, "events", "events_fts", "event_id", "tokens"
            )
            store.conn.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('version', '2')"
            )
        return {"schema_version": MEMORY_SCHEMA_VERSION, "rebuilt_fts": rebuilt}
    finally:
        store.close()


def _ensure_chroma_collections(directory: str) -> Dict[str, Any]:
    from chromadb import PersistentClient
    from chromadb.config import Settings

    client = PersistentClient(
        path=directory, settings=Settings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        name=memory_config.CHROMADB_EVENTS_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    return {"collections": [collection.name]}


def migrate_memory(
    paths: Dict[str, Any] | None = None, dry_run: bool = False
) -> Dict[str, Any]:
    """把记忆系统结构与配置迁移到当前版本；单步失败不影响其它步骤。"""
    p = _paths(paths)
    result: Dict[str, Any] = {
        "dry_run": dry_run,
        "config": None,
        "memory_db": None,
        "vector": None,
        "errors": [],
    }
    if dry_run:
        return result

    # 1. 配置文件（memory.json 等托管配置）
    try:
        from src.utils.config_migration import ConfigSpec, migrate_configs

        if paths is None:
            result["config"] = migrate_configs()
        else:
            from src.memory.settings import DEFAULTS, DEFAULT_KEYS, DEPRECATED_KEYS

            spec = ConfigSpec(
                "memory",
                p["memory_json"],
                lambda: dict(DEFAULTS),
                deprecated=DEPRECATED_KEYS,
                required=DEFAULT_KEYS,
            )
            result["config"] = migrate_configs(
                [spec],
                backup_dir=os.path.join(os.path.dirname(p["memory_json"]), "backups"),
            )
    except Exception as e:
        result["errors"].append(f"配置迁移失败: {e}")

    # 2. SQLite 结构（仅处理已存在的库，不主动为新用户建库）
    if os.path.exists(p["memory_db"]):
        try:
            result["memory_db"] = _ensure_memory_db(p["memory_db"])
        except Exception as e:
            result["errors"].append(f"记忆库迁移失败: {e}")

    # 3. 向量库 collection（仅当向量库文件已存在）
    if os.path.exists(os.path.join(p["chroma_dir"], "chroma.sqlite3")):
        try:
            result["vector"] = _ensure_chroma_collections(p["chroma_dir"])
        except Exception as e:
            result["errors"].append(f"向量库迁移失败: {e}")

    return result


# ==========================================
# 启动检查
# ==========================================


def run_startup_check() -> Dict[str, Any]:
    """启动检查：检测 → 有问题自动迁移 → 复检；仍未解决的问题打印日志。"""
    before = inspect_memory()
    migration = None
    if not before["ok"]:
        migration = migrate_memory()
    after = inspect_memory()
    if not after["ok"]:
        print(
            f"[Warn][Memory] {len(after['issues'])} memory issue(s) still unresolved; "
            "see the memory settings page for details."
        )
    return {"before": before, "migration": migration, "health": after}
