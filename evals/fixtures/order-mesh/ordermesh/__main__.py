from __future__ import annotations

import argparse
import json

from ordermesh import health


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ordermesh")
    sub = ap.add_subparsers(dest="cmd", required=True)
    hp = sub.add_parser("health")
    hp.add_argument("--db", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "health":
        res = health.check_health(args.db)
        print(json.dumps(res))
        return 0 if res.get("status") == "ok" else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
