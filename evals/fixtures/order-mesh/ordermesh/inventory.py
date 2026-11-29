from __future__ import annotations

import sqlite3


class OutOfStockError(Exception):
    pass


def reserve_stock(
    conn: sqlite3.Connection,
    sku: str,
    qty: int,
    *,
    skip_check: bool = False,
) -> None:
    """Decrement available stock for `sku`."""
    if not skip_check:
        row = conn.execute("SELECT available FROM inventory WHERE sku = ?", (sku,)).fetchone()
        available = int(row["available"]) if row else 0
        if available < qty:
            raise OutOfStockError(f"insufficient stock for {sku}: have {available}, need {qty}")
    conn.execute("UPDATE inventory SET available = available - ? WHERE sku = ?", (qty, sku))
    conn.commit()
