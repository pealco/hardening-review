from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    claimed_at REAL,
    updated_at REAL NOT NULL,
    last_error TEXT
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    conn.commit()
    return conn


def enqueue(
    conn: sqlite3.Connection, tenant_id: str, payload: str, now: float | None = None
) -> int:
    ts = time.time() if now is None else now
    cur = conn.execute(
        "INSERT INTO events (tenant_id, payload, status, updated_at) VALUES (?, ?, 'pending', ?)",
        (tenant_id, payload, ts),
    )
    conn.commit()
    return int(cur.lastrowid)


def claim_pending(
    conn: sqlite3.Connection, limit: int = 50, now: float | None = None
) -> list[dict]:
    ts = time.time() if now is None else now
    rows = conn.execute(
        "SELECT id, tenant_id, payload, status, attempts, claimed_at "
        "FROM events WHERE status = 'pending' ORDER BY id ASC LIMIT ?",
        (limit,),
    ).fetchall()
    ids = [r["id"] for r in rows]
    if ids:
        placeholders = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE events SET status = 'in_progress', claimed_at = ?, updated_at = ? "
            f"WHERE id IN ({placeholders})",
            [ts, ts, *ids],
        )
        conn.commit()
    return [dict(r) for r in rows]


def mark_done(conn: sqlite3.Connection, event_id: int, now: float | None = None) -> None:
    ts = time.time() if now is None else now
    conn.execute(
        "UPDATE events SET status = 'done', updated_at = ?, last_error = NULL WHERE id = ?",
        (ts, event_id),
    )
    conn.commit()


def mark_failed(
    conn: sqlite3.Connection,
    event_id: int,
    error: str,
    dead_letter: bool = False,
    now: float | None = None,
) -> None:
    ts = time.time() if now is None else now
    status = "dead_letter" if dead_letter else "failed"
    conn.execute(
        "UPDATE events SET status = ?, attempts = attempts + 1, updated_at = ?, last_error = ? "
        "WHERE id = ?",
        (status, ts, error[:500], event_id),
    )
    conn.commit()
