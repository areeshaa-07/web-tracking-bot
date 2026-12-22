"""Retention pruning."""

from __future__ import annotations

import db

DEFAULT_RETENTION = {"snapshots": 20, "change_logs": 100, "price_history": 365}


def _retention() -> dict:
    raw = db.get_setting("retention")
    if isinstance(raw, dict):
        return {**DEFAULT_RETENTION, **raw}
    return dict(DEFAULT_RETENTION)


def _prune(table: str, watcher_id: int, keep: int) -> int:
    if keep <= 0:
        return 0
    with db.db_session() as conn:
        rows = conn.execute(
            f"SELECT id FROM {table} WHERE watcher_id=? ORDER BY id DESC LIMIT -1 OFFSET ?",
            (watcher_id, keep),
        ).fetchall()
        ids = [r["id"] for r in rows]
        if not ids:
            return 0
        placeholders = ",".join("?" * len(ids))
        conn.execute(f"DELETE FROM {table} WHERE id IN ({placeholders})", ids)
        return len(ids)


def prune_all() -> dict[str, int]:
    cfg = _retention()
    totals = {"snapshots": 0, "change_logs": 0, "price_history": 0}
    for w in db.list_watchers():
        totals["snapshots"] += _prune("snapshots", w["id"], cfg["snapshots"])
        totals["change_logs"] += _prune("change_logs", w["id"], cfg["change_logs"])
        totals["price_history"] += _prune("price_history", w["id"], cfg["price_history"])
    return totals