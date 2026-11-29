from __future__ import annotations

import csv
import io
from pathlib import Path

from ordermesh import db, formatting


def export_orders_csv(db_path: str | Path) -> str:
    # TODO: add Excel export format later
    conn = db.connect(db_path)
    try:
        rows = conn.execute("SELECT id, customer_id, sku, qty, total_cents, status FROM orders ORDER BY id").fetchall()
    finally:
        conn.close()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "customer_id", "sku", "qty", "total", "status"])
    for r in rows:
        writer.writerow([r["id"], r["customer_id"], r["sku"], r["qty"], formatting.format_usd(r["total_cents"]), r["status"]])
    return buf.getvalue()
