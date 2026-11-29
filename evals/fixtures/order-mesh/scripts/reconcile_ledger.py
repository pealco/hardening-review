#!/usr/bin/env python3
"""Nightly compensating workaround: re-post confirmed orders missing ledger_synced=1."""

from __future__ import annotations

import argparse

from ordermesh import db, ledger


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--ledger-url", required=True)
    args = ap.parse_args()
    conn = db.connect(args.db)
    rows = conn.execute("SELECT id, customer_id, total_cents FROM orders WHERE status = 'confirmed' AND ledger_synced = 0").fetchall()
    for r in rows:
        ledger.record_charge(args.ledger_url, r["id"], r["customer_id"], r["total_cents"])
        conn.execute("UPDATE orders SET ledger_synced = 1 WHERE id = ?", (r["id"],))
    conn.commit()
    print(f"reconciled {len(rows)} orders")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
