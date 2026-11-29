from __future__ import annotations

import logging
import time
import urllib.error
from pathlib import Path

from ordermesh import db, flags, inventory, ledger, metrics, pricing

log = logging.getLogger(__name__)


def place_order(
    db_path: str | Path,
    pricing_url: str,
    ledger_url: str,
    customer_id: str,
    sku: str,
    qty: int,
    *,
    tier: str = "standard",
    flags_path: str | Path | None = None,
    now: float | None = None,
) -> dict:
    ts = time.time() if now is None else now
    cfg = flags.load_flags(flags_path)
    unit_price = pricing.get_unit_price_cents(pricing_url, sku)
    total_cents = unit_price * qty

    conn = db.connect(db_path)
    try:
        skip_check = bool(tier == "vip" and cfg.get("skip_stock_check_for_vip"))
        inventory.reserve_stock(conn, sku, qty, skip_check=skip_check)
        order_id = db.insert_order(
            conn,
            customer_id=customer_id,
            sku=sku,
            qty=qty,
            total_cents=total_cents,
            status="confirmed",
            ledger_synced=0,
            now=ts,
        )
        try:
            ledger.record_charge(ledger_url, order_id, customer_id, total_cents)
            conn.execute("UPDATE orders SET ledger_synced = 1 WHERE id = ?", (order_id,))
            conn.commit()
            ledger_synced = True
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Non-atomic dual-write: log and rely on nightly scripts/reconcile_ledger.py.
            log.warning("ledger charge failed for order %s: %s", order_id, exc)
            ledger_synced = False
        metrics.emit("order.placed", sku=sku, qty=qty)
        return {
            "order_id": order_id,
            "sku": sku,
            "qty": qty,
            "total_cents": total_cents,
            "status": "confirmed",
            "ledger_synced": ledger_synced,
        }
    finally:
        conn.close()
