"""SQLite persistence layer for Web Tracking Bot (Complete)."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Optional


def _db_path() -> str:
    return os.environ.get("WTB_DB_PATH", "web_tracking_bot.db")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


DB_PATH = _db_path()

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS watchers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    url           TEXT    NOT NULL,
    kind          TEXT    NOT NULL CHECK (kind IN ('notice', 'product')),
    keywords      TEXT    DEFAULT '',
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    NOT NULL,
    last_checked  TEXT,
    last_status   TEXT    DEFAULT 'never',
    last_hash     TEXT
);

CREATE TABLE IF NOT EXISTS snapshots (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id     INTEGER NOT NULL REFERENCES watchers(id) ON DELETE CASCADE,
    text_hash      TEXT    NOT NULL,
    content        TEXT    NOT NULL,
    scope          TEXT    DEFAULT 'full',
    created_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS change_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id  INTEGER NOT NULL REFERENCES watchers(id) ON DELETE CASCADE,
    old_hash    TEXT,
    new_hash    TEXT,
    similarity  REAL,
    diff_text   TEXT,
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS price_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id   INTEGER NOT NULL REFERENCES watchers(id) ON DELETE CASCADE,
    title        TEXT,
    price        REAL    NOT NULL,
    currency     TEXT,
    source       TEXT,
    recorded_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS market_sources (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id  INTEGER NOT NULL REFERENCES watchers(id) ON DELETE CASCADE,
    label       TEXT    NOT NULL,
    url         TEXT    NOT NULL,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id  INTEGER,
    kind        TEXT    NOT NULL,
    message     TEXT    NOT NULL,
    channel     TEXT    NOT NULL,
    success     INTEGER NOT NULL,
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

CREATE TABLE IF NOT EXISTS agent_traces (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id  INTEGER,
    phase       TEXT    NOT NULL,
    detail      TEXT    NOT NULL,
    created_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_snapshots_watcher ON snapshots(watcher_id, created_at);
CREATE INDEX IF NOT EXISTS idx_changes_watcher   ON change_logs(watcher_id, created_at);
CREATE INDEX IF NOT EXISTS idx_prices_watcher    ON price_history(watcher_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_alerts_watcher    ON alerts_log(watcher_id, created_at);
CREATE INDEX IF NOT EXISTS idx_market_watcher    ON market_sources(watcher_id);
CREATE INDEX IF NOT EXISTS idx_traces_watcher    ON agent_traces(watcher_id, created_at);
"""


@contextmanager
def db_session(db_path: Optional[str] = None):
    db_path = db_path or _db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.DatabaseError:
        pass
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(snapshots)")}
    if "scope" not in cols:
        conn.execute("ALTER TABLE snapshots ADD COLUMN scope TEXT DEFAULT 'full'")


def init_db(db_path: Optional[str] = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate(conn)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def get_setting(key: str, default: Any = None) -> Any:
    with db_session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row is None:
        return default
    raw = row["value"]
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw


def set_setting(key: str, value: Any) -> None:
    if not isinstance(value, str):
        value = json.dumps(value)
    with db_session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


# ---------------------------------------------------------------------------
# Watchers
# ---------------------------------------------------------------------------

def add_watcher(name: str, url: str, kind: str = "notice", keywords: str = "") -> int:
    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO watchers (name, url, kind, keywords, active, created_at, last_status)
               VALUES (?, ?, ?, ?, 1, ?, 'never')""",
            (name.strip(), url.strip(), kind, keywords.strip(), now_iso()),
        )
        return cur.lastrowid


def list_watchers(active_only: bool = False) -> list[dict[str, Any]]:
    with db_session() as conn:
        q = "SELECT * FROM watchers"
        if active_only:
            q += " WHERE active = 1"
        q += " ORDER BY id DESC"
        return [dict(r) for r in conn.execute(q).fetchall()]


def get_watcher(watcher_id: int) -> Optional[dict[str, Any]]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM watchers WHERE id=?", (watcher_id,)).fetchone()
        return dict(row) if row else None


def set_watcher_active(watcher_id: int, active: int) -> None:
    with db_session() as conn:
        conn.execute("UPDATE watchers SET active=? WHERE id=?", (int(bool(active)), watcher_id))


def delete_watcher(watcher_id: int) -> None:
    with db_session() as conn:
        conn.execute("DELETE FROM watchers WHERE id=?", (watcher_id,))


def update_watcher_status(watcher_id: int, status: str, last_hash: Optional[str] = None) -> None:
    with db_session() as conn:
        if last_hash is not None:
            conn.execute(
                "UPDATE watchers SET last_checked=?, last_status=?, last_hash=? WHERE id=?",
                (now_iso(), status, last_hash, watcher_id),
            )
        else:
            conn.execute(
                "UPDATE watchers SET last_checked=?, last_status=? WHERE id=?",
                (now_iso(), status, watcher_id),
            )


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------

def save_snapshot(watcher_id: int, text_hash: str, content: str, scope: str = "full") -> int:
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO snapshots (watcher_id, text_hash, content, scope, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (watcher_id, text_hash, content, scope, now_iso()),
        )
        return cur.lastrowid


def get_latest_snapshot(watcher_id: int) -> Optional[dict[str, Any]]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM snapshots WHERE watcher_id=? ORDER BY id DESC LIMIT 1",
            (watcher_id,),
        ).fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Change logs
# ---------------------------------------------------------------------------

def add_change_log(watcher_id: int, old_hash: str, new_hash: str, similarity: float, diff_text: str) -> int:
    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO change_logs (watcher_id, old_hash, new_hash, similarity, diff_text, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (watcher_id, old_hash, new_hash, similarity, diff_text, now_iso()),
        )
        return cur.lastrowid


def list_change_logs(watcher_id: Optional[int] = None, limit: int = 50) -> list[dict[str, Any]]:
    with db_session() as conn:
        if watcher_id is None:
            rows = conn.execute("SELECT * FROM change_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM change_logs WHERE watcher_id=? ORDER BY id DESC LIMIT ?",
                (watcher_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]


def get_change_log(log_id: int) -> Optional[dict[str, Any]]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM change_logs WHERE id=?", (log_id,)).fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Price history
# ---------------------------------------------------------------------------

def add_price_record(watcher_id: int, title: Optional[str], price: float,
                     currency: Optional[str], source: str) -> int:
    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO price_history (watcher_id, title, price, currency, source, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (watcher_id, title, price, currency, source, now_iso()),
        )
        return cur.lastrowid


def get_price_history(watcher_id: int, limit: int = 100) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM price_history WHERE watcher_id=? ORDER BY id DESC LIMIT ?",
            (watcher_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


# ---------------------------------------------------------------------------
# Market sources
# ---------------------------------------------------------------------------

def add_market_source(watcher_id: int, label: str, url: str) -> int:
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO market_sources (watcher_id, label, url, active, created_at) "
            "VALUES (?, ?, ?, 1, ?)",
            (watcher_id, label.strip(), url.strip(), now_iso()),
        )
        return cur.lastrowid


def list_market_sources(watcher_id: int) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM market_sources WHERE watcher_id=? ORDER BY id",
            (watcher_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def delete_market_source(source_id: int) -> None:
    with db_session() as conn:
        conn.execute("DELETE FROM market_sources WHERE id=?", (source_id,))


def set_market_source_active(source_id: int, active: int) -> None:
    with db_session() as conn:
        conn.execute("UPDATE market_sources SET active=? WHERE id=?", (int(bool(active)), source_id))


# ---------------------------------------------------------------------------
# Alerts log
# ---------------------------------------------------------------------------

def add_alert_log(watcher_id: Optional[int], kind: str, message: str,
                  channel: str, success: int) -> int:
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO alerts_log (watcher_id, kind, message, channel, success, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (watcher_id, kind, message, channel, int(bool(success)), now_iso()),
        )
        return cur.lastrowid


def list_alerts(limit: int = 200, watcher_id: Optional[int] = None) -> list[dict[str, Any]]:
    with db_session() as conn:
        if watcher_id is None:
            rows = conn.execute(
                """SELECT a.*, w.name AS watcher_name
                   FROM alerts_log a
                   LEFT JOIN watchers w ON w.id = a.watcher_id
                   ORDER BY a.id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT a.*, w.name AS watcher_name
                   FROM alerts_log a
                   LEFT JOIN watchers w ON w.id = a.watcher_id
                   WHERE a.watcher_id = ?
                   ORDER BY a.id DESC LIMIT ?""",
                (watcher_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Agent Traces
# ---------------------------------------------------------------------------

def add_agent_trace(watcher_id: Optional[int], phase: str, detail: str) -> int:
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO agent_traces (watcher_id, phase, detail, created_at) "
            "VALUES (?, ?, ?, ?)",
            (watcher_id, phase, detail, now_iso()),
        )
        return cur.lastrowid


def list_agent_traces(watcher_id: Optional[int] = None, limit: int = 50) -> list[dict[str, Any]]:
    with db_session() as conn:
        if watcher_id is None:
            rows = conn.execute(
                "SELECT * FROM agent_traces ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM agent_traces WHERE watcher_id=? ORDER BY id DESC LIMIT ?",
                (watcher_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

def stats() -> dict[str, int]:
    with db_session() as conn:
        return {
            "watchers": conn.execute("SELECT COUNT(*) FROM watchers").fetchone()[0],
            "snapshots": conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0],
            "change_logs": conn.execute("SELECT COUNT(*) FROM change_logs").fetchone()[0],
            "price_history": conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0],
            "alerts": conn.execute("SELECT COUNT(*) FROM alerts_log").fetchone()[0],
        }