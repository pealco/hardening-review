from __future__ import annotations

import argparse
import json
import sys

from relay import health, worker


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="relay")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run_p = sub.add_parser("run-once")
    run_p.add_argument("--db", required=True)
    run_p.add_argument("--config-url", required=True)
    run_p.add_argument("--limit", type=int, default=50)
    run_p.add_argument("--now", type=float, default=None)

    health_p = sub.add_parser("health")
    health_p.add_argument("--db", required=True)

    args = ap.parse_args(argv)
    if args.cmd == "run-once":
        result = worker.run_once(
            args.db, args.config_url, limit=args.limit, now=args.now
        )
        print(json.dumps(result))
        return 0
    if args.cmd == "health":
        result = health.check_health(args.db)
        print(json.dumps(result))
        return 0 if result.get("status") == "ok" else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
