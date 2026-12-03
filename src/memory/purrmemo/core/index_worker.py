"""SQLite → Chroma 的事件索引同步与对账（SPEC-049）。"""

from __future__ import annotations

from .storage.outbox import backoff, enqueue, fetch_pending, remove


def process_event_outbox(store, vector_engine, limit: int = 100) -> int:
    """把 events 库的 outbox 同步到 Chroma，返回成功条数。"""
    if vector_engine is None:
        return 0

    rows = fetch_pending(store.conn, limit=limit)
    synced = 0
    for row in rows:
        memory_id = row["memory_id"]
        try:
            if row["op"] == "delete":
                ok = bool(vector_engine.delete_event_vectors([memory_id]))
            else:
                record = store.get_event(memory_id)
                if record:
                    ok = bool(
                        vector_engine.insert_event_vector(
                            memory_id,
                            record["content"],
                            record.get("created_at"),
                        )
                    )
                else:
                    ok = bool(vector_engine.delete_event_vectors([memory_id]))
        except Exception as exc:
            print(f"[Error][Memory] Failed to sync event {memory_id}: {exc}")
            ok = False

        if ok:
            with store.conn:
                remove(store.conn, memory_id)
            synced += 1
        else:
            with store.conn:
                backoff(store.conn, memory_id, row["attempts"] + 1)
    return synced


def _reconcile_one(conn, sqlite_ids, vector_ids, delete_vectors) -> dict:
    sqlite_set = set(sqlite_ids)
    vector_set = set(vector_ids)

    orphan_ids = [record_id for record_id in vector_set if record_id not in sqlite_set]
    if orphan_ids:
        delete_vectors(orphan_ids)

    missing_ids = [record_id for record_id in sqlite_set if record_id not in vector_set]
    if missing_ids:
        with conn:
            for record_id in missing_ids:
                enqueue(conn, record_id, "upsert")

    return {"orphans": len(orphan_ids), "missing": len(missing_ids)}


def reconcile(store, vector_engine) -> dict:
    """启动/每日对账：清孤儿向量，为缺失向量补投 upsert。"""
    if vector_engine is None:
        return {"events": {}}

    stats = _reconcile_one(
        store.conn,
        store.list_existing_event_ids(),
        vector_engine.list_event_ids(),
        vector_engine.delete_event_vectors,
    )
    return {"events": stats}
