from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'recorded',
    last_error TEXT,
    created_at REAL NOT NULL
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    conn.commit()
    return conn


def record_receipt(
    db_path: str | Path,
    receipt_id: str,
    account_id: str,
    amount_cents: int,
    *,
    now: float | None = None,
) -> bool:
    """Idempotently record a receipt. Returns True if newly recorded, False if duplicate."""
    if amount_cents <= 0:
        raise ValueError("amount_cents must be positive")
    ts = time.time() if now is None else now
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT OR IGNORE INTO receipts (receipt_id, account_id, amount_cents, status, created_at) "
            "VALUES (?, ?, ?, 'recorded', ?)",
            (receipt_id, account_id, amount_cents, ts),
        )
        conn.commit()
        return cur.rowcount == 1
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_health(db_path: str | Path) -> dict[str, object]:
    conn = connect(db_path)
    try:
        failed = conn.execute("SELECT COUNT(*) FROM receipts WHERE status = 'failed'").fetchone()[0]
        return {"status": "degraded" if failed > 0 else "ok", "failed": int(failed)}
    finally:
        conn.close()
