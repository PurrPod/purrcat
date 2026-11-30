"""事件与用户画像的 SQLite 事实源（SPEC-049）。

事件参与 FTS 与向量检索；画像只做全量读取，不建索引。
旧 ``events.db`` / ``experiences.db`` 不再读写。
"""

from __future__ import annotations

import os
import sqlite3
import threading

from src.memory.config import MEMORY_DB_PATH

from .purrmemo.core.clock import now_iso
from .purrmemo.core.filters import build_fts_query, build_fts_query_or, tokenize_for_fts
from .purrmemo.core.ids import content_hash_for, event_id_for, profile_id_for
from .purrmemo.core.storage.outbox import enqueue, ensure_outbox

_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    content TEXT NOT NULL UNIQUE,
    content_hash TEXT NOT NULL UNIQUE,
    remark TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

_EVENTS_FTS_DDL = """
CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
    event_id UNINDEXED,
    tokens,
    tokenize='unicode61'
)
"""

_PROFILES_DDL = """
CREATE TABLE IF NOT EXISTS profiles (
    profile_id TEXT PRIMARY KEY,
    content TEXT NOT NULL UNIQUE,
    content_hash TEXT NOT NULL UNIQUE,
    remark TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


class MemoryStore:
    """events / profiles 的增删查与事件 FTS。"""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path if db_path is not None else MEMORY_DB_PATH
        self._lock = threading.RLock()
        self.conn = None
        self._init_db()

    def _init_db(self) -> None:
        directory = os.path.dirname(self.db_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        with self.conn:
            self.conn.execute(_EVENTS_DDL)
            self.conn.execute(_EVENTS_FTS_DDL)
            self.conn.execute(_PROFILES_DDL)
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_created_at"
                " ON events (created_at)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_profiles_created_at"
                " ON profiles (created_at)"
            )
            ensure_outbox(self.conn)

    # ── 写 ──
    @staticmethod
    def _remark(session_id: str | None) -> str:
        return f"来源于 session_{session_id or 'unknown'}"

    def _add(
        self,
        table: str,
        id_column: str,
        record_id: str,
        content: str,
        session_id: str | None,
        created_at: str | None,
    ) -> dict:
        content = (content or "").strip()
        if not content:
            raise ValueError("记忆内容不能为空")

        content_hash = content_hash_for(content)
        remark = self._remark(session_id)
        timestamp = created_at or now_iso()

        with self._lock:
            with self.conn:
                existing = self.conn.execute(
                    f"SELECT * FROM {table} WHERE content_hash = ? OR content = ?",
                    (content_hash, content),
                ).fetchone()
                if existing:
                    return {**dict(existing), "is_new": False}

                self.conn.execute(
                    f"""
                    INSERT INTO {table}
                        ({id_column}, content, content_hash, remark, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (record_id, content, content_hash, remark, timestamp),
                )
                if table == "events":
                    self._write_fts(self.conn, record_id, content)
                    enqueue(self.conn, record_id, "upsert")

        return {
            id_column: record_id,
            "content": content,
            "content_hash": content_hash,
            "remark": remark,
            "created_at": timestamp,
            "is_new": True,
        }

    def add_event(
        self, content: str, session_id: str | None = None, created_at: str | None = None
    ) -> dict:
        content = (content or "").strip()
        record_id = event_id_for(content)
        return self._add(
            "events", "event_id", record_id, content, session_id, created_at
        )

    def add_profile(
        self, content: str, session_id: str | None = None, created_at: str | None = None
    ) -> dict:
        content = (content or "").strip()
        record_id = profile_id_for(content)
        return self._add(
            "profiles", "profile_id", record_id, content, session_id, created_at
        )

    @staticmethod
    def _write_fts(conn, event_id: str, content: str) -> None:
        conn.execute("DELETE FROM events_fts WHERE event_id = ?", (event_id,))
        conn.execute(
            "INSERT INTO events_fts (event_id, tokens) VALUES (?, ?)",
            (event_id, tokenize_for_fts(content)),
        )

    # ── 读 ──
    def get_event(self, event_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_profile(self, profile_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM profiles WHERE profile_id = ?", (profile_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_events(
        self,
        limit: int = 30,
        offset: int = 0,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> list[dict]:
        sql = "SELECT * FROM events"
        params: list = []
        if start_time and end_time:
            sql += " WHERE created_at >= ? AND created_at <= ?"
            params.extend([start_time, end_time])
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, max(0, offset)])
        with self._lock:
            rows = self.conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def list_profiles(self, limit: int = 30, offset: int = 0) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM profiles ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, max(0, offset)),
            ).fetchall()
        return [dict(row) for row in rows]

    def all_profiles(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM profiles ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    def profiles_text(self) -> str:
        """按 created_at 升序拼接全部画像正文，供 @MEMORY 注入。"""
        return "\n".join(record["content"] for record in self.all_profiles())

    def count_events(self) -> int:
        with self._lock:
            return self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    def count_profiles(self) -> int:
        with self._lock:
            return self.conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]

    def list_existing_event_ids(self) -> list[str]:
        with self._lock:
            rows = self.conn.execute("SELECT event_id FROM events").fetchall()
        return [row[0] for row in rows]

    def list_events_for_index(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT event_id, content, created_at FROM events ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    # ── 删除 ──
    def delete_record(self, record_id: str) -> dict | None:
        if not record_id:
            return None
        if record_id.startswith("prf_"):
            return self.delete_profile(record_id)
        return self.delete_event(record_id)

    def delete_event(self, event_id: str) -> dict | None:
        with self._lock:
            with self.conn:
                row = self.conn.execute(
                    "SELECT * FROM events WHERE event_id = ?", (event_id,)
                ).fetchone()
                if not row:
                    return None
                snapshot = dict(row)
                self.conn.execute(
                    "DELETE FROM events_fts WHERE event_id = ?", (event_id,)
                )
                self.conn.execute("DELETE FROM events WHERE event_id = ?", (event_id,))
                enqueue(self.conn, event_id, "delete")
        return snapshot

    def delete_profile(self, profile_id: str) -> dict | None:
        with self._lock:
            with self.conn:
                row = self.conn.execute(
                    "SELECT * FROM profiles WHERE profile_id = ?", (profile_id,)
                ).fetchone()
                if not row:
                    return None
                snapshot = dict(row)
                self.conn.execute(
                    "DELETE FROM profiles WHERE profile_id = ?", (profile_id,)
                )
        return snapshot

    def update_record(self, record_id: str, content: str) -> dict | None:
        """按记录 ID 更新正文；ID、来源与创建时间保持不变。"""
        if not record_id:
            return None
        if record_id.startswith("prf_"):
            return self.update_profile(record_id, content)
        return self.update_event(record_id, content)

    def update_event(self, event_id: str, content: str) -> dict | None:
        content = (content or "").strip()
        if not content:
            raise ValueError("事件内容不能为空")
        content_hash = content_hash_for(content)

        with self._lock:
            with self.conn:
                row = self.conn.execute(
                    "SELECT * FROM events WHERE event_id = ?", (event_id,)
                ).fetchone()
                if not row:
                    return None
                conflict = self.conn.execute(
                    "SELECT event_id FROM events"
                    " WHERE (content_hash = ? OR content = ?) AND event_id != ?",
                    (content_hash, content, event_id),
                ).fetchone()
                if conflict:
                    raise ValueError("相同内容已存在于另一条事件")
                self.conn.execute(
                    "UPDATE events SET content = ?, content_hash = ?, remark = ?"
                    " WHERE event_id = ?",
                    (content, content_hash, "用户手动修改", event_id),
                )
                self._write_fts(self.conn, event_id, content)
                enqueue(self.conn, event_id, "upsert")
        return self.get_event(event_id)

    def update_profile(self, profile_id: str, content: str) -> dict | None:
        content = (content or "").strip()
        if not content:
            raise ValueError("画像内容不能为空")
        content_hash = content_hash_for(content)

        with self._lock:
            with self.conn:
                row = self.conn.execute(
                    "SELECT * FROM profiles WHERE profile_id = ?", (profile_id,)
                ).fetchone()
                if not row:
                    return None
                conflict = self.conn.execute(
                    "SELECT profile_id FROM profiles"
                    " WHERE (content_hash = ? OR content = ?) AND profile_id != ?",
                    (content_hash, content, profile_id),
                ).fetchone()
                if conflict:
                    raise ValueError("相同内容已存在于另一条画像")
                self.conn.execute(
                    "UPDATE profiles SET content = ?, content_hash = ?, remark = ?"
                    " WHERE profile_id = ?",
                    (content, content_hash, "用户手动修改", profile_id),
                )
        return self.get_profile(profile_id)

    # ── 检索 ──
    def _run_fts(self, query_str: str, start_time, end_time, limit) -> list[dict]:
        sql = """
        SELECT e.event_id, e.content, e.created_at, e.remark, f.rank
        FROM events_fts f
        JOIN events e ON f.event_id = e.event_id
        WHERE events_fts MATCH ?
        """
        params: list = [query_str]
        if start_time and end_time:
            sql += " AND e.created_at >= ? AND e.created_at <= ?"
            params.extend([start_time, end_time])
        sql += " ORDER BY f.rank LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [
            {
                "event_id": row["event_id"],
                "content": row["content"],
                "created_at": row["created_at"],
                "remark": row["remark"],
                "score": abs(row["rank"]),
            }
            for row in rows
        ]

    def search_fts(
        self,
        query: str,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """FTS5 检索；AND 零结果时用 OR 降级重试一次。"""
        and_query = build_fts_query(query)
        if not and_query:
            return []
        with self._lock:
            hits = self._run_fts(and_query, start_time, end_time, limit)
            if hits:
                return hits
            or_query = build_fts_query_or(query)
            if or_query and or_query != and_query:
                return self._run_fts(or_query, start_time, end_time, limit)
        return []

    def close(self) -> None:
        with self._lock:
            if self.conn:
                self.conn.close()
                self.conn = None


_default_store: MemoryStore | None = None


def get_store() -> MemoryStore:
    """默认库的单例；测试可注入 ``MemoryStore(db_path=...)`` 绕过。"""
    global _default_store
    if _default_store is None:
        _default_store = MemoryStore()
    return _default_store
