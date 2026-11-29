from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory (
    sku TEXT PRIMARY KEY,
    available INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT NOT NULL,
    sku TEXT NOT NULL,
    qty INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    status TEXT NOT NULL,
    ledger_synced INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    last_error TEXT
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def set_stock(conn: sqlite3.Connection, sku: str, available: int) -> None:
    conn.execute(
        "INSERT INTO inventory (sku, available) VALUES (?, ?) "
        "ON CONFLICT(sku) DO UPDATE SET available = excluded.available",
        (sku, available),
    )
    conn.commit()


def get_stock(conn: sqlite3.Connection, sku: str) -> int:
    row = conn.execute("SELECT available FROM inventory WHERE sku = ?", (sku,)).fetchone()
    return int(row["available"]) if row else 0


def insert_order(
    conn: sqlite3.Connection,
    customer_id: str,
    sku: str,
    qty: int,
    total_cents: int,
    status: str = "confirmed",
    ledger_synced: int = 0,
    last_error: str | None = None,
    now: float | None = None,
) -> int:
    ts = time.time() if now is None else now
    cur = conn.execute(
        "INSERT INTO orders (customer_id, sku, qty, total_cents, status, ledger_synced, created_at, last_error) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (customer_id, sku, qty, total_cents, status, ledger_synced, ts, last_error),
    )
    conn.commit()
    return int(cur.lastrowid)
