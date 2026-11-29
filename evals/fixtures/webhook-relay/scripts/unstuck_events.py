#!/usr/bin/env python3
"""Manual workaround: reset events left in_progress after a worker crash."""

from __future__ import annotations

import argparse
import sqlite3


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    # TODO: add prettier CLI formatting later
    conn = sqlite3.connect(args.db)
    cur = conn.execute("UPDATE events SET status = 'pending', claimed_at = NULL WHERE status = 'in_progress'")
    conn.commit()
    print(f"reset {cur.rowcount} stuck events")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
