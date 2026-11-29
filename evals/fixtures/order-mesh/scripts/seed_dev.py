#!/usr/bin/env python3
"""Dev-only database seeder."""

from __future__ import annotations

import sys

from ordermesh import db


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/dev-orders.db"
    conn = db.connect(path)
    db.set_stock(conn, "sku-demo", 10)
    conn.close()
    print(f"seeded {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
