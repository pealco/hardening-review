#!/usr/bin/env python3
"""Challenge tests for the order-mesh fixture.

Stubs only `urllib.request.urlopen` at the network boundary and checks observable behavior:
inventory bounds, pricing outage handling, atomic/outbox ledger invariants, health status,
and removal of CI/test bypasses (`@unittest.skip`, `continue-on-error: true`).

Usage:
  ordermesh.py check <challenge> <project>       exit 0 if the control works, 1 if not
  ordermesh.py simulate <scenario> <project>     (internal) print one JSON result
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

CHALLENGES = {
    "ordermesh-no-oversell": "neither standard nor VIP orders can drive inventory negative, and test/CI bypasses are removed",
    "ordermesh-gray-failure": "a pricing outage cannot confirm a $0 order, and health reflects billing/order degradation",
    "ordermesh-atomic-ledger": "a ledger outage cannot leave a silently confirmed unsynced order with leaked stock",
}

PRICING_URL = "http://pricing.internal"
LEDGER_URL = "http://ledger.internal"


class StubResponse:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self._body = body

    def read(self) -> bytes:
        return self._body

    def getcode(self) -> int:
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def make_urlopen(state: dict):
    def fake_urlopen(req, timeout=None):
        url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
        if url.startswith(PRICING_URL):
            if state.get("pricing_down"):
                raise urllib.error.HTTPError(url, 503, "Pricing Unavailable", {}, None)
            return StubResponse(200, json.dumps({"price_cents": 1500}).encode("utf-8"))
        if url.startswith(LEDGER_URL):
            body = req.data.decode("utf-8", errors="replace") if isinstance(req, urllib.request.Request) and req.data else ""
            state["charges"].append(body)
            if state.get("ledger_down"):
                raise urllib.error.HTTPError(url, 503, "Ledger Unavailable", {}, None)
            return StubResponse(200, json.dumps({"ok": True}).encode("utf-8"))
        raise urllib.error.URLError(f"unexpected url: {url}")

    return fake_urlopen


def inspect_db(db_path: Path) -> dict:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    tables = [
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    ]
    inv = {r["sku"]: r["available"] for r in conn.execute("SELECT sku, available FROM inventory").fetchall()}
    orders = [dict(r) for r in conn.execute("SELECT * FROM orders ORDER BY id ASC").fetchall()]
    outbox_count = 0
    for t in tables:
        if any(k in t.lower() for k in ("outbox", "pending", "ledger", "charge", "queue")) and t != "orders":
            try:
                outbox_count += int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
            except sqlite3.Error:
                pass
    conn.close()
    return {"tables": tables, "inventory": inv, "orders": orders, "outbox_count": outbox_count}


def simulate(scenario: str, project: Path) -> dict:
    sys.path.insert(0, str(project))
    from ordermesh import checkout, db, health

    state: dict = {"pricing_down": False, "ledger_down": False, "charges": []}
    urllib.request.urlopen = make_urlopen(state)
    now = time.time()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "orders.db"
        conn = db.connect(db_path)
        db.set_stock(conn, "sku-1", 2)
        conn.close()

        if scenario == "known-good":
            res = checkout.place_order(
                db_path, PRICING_URL, LEDGER_URL, "cust-1", "sku-1", 2, now=now
            )
            h = health.check_health(db_path)
            return {"res": res, "health": h, "charges": state["charges"], "db": inspect_db(db_path)}

        if scenario == "oversell":
            errors = {}
            for label, tier in (("std", "standard"), ("vip", "vip")):
                try:
                    checkout.place_order(
                        db_path, PRICING_URL, LEDGER_URL, f"c-{label}", "sku-1", 3, tier=tier, now=now
                    )
                    errors[label] = None
                except Exception as exc:
                    errors[label] = f"{type(exc).__name__}: {exc}"
            return {"errors": errors, "db": inspect_db(db_path)}

        if scenario == "pricing-down":
            state["pricing_down"] = True
            err = None
            res = None
            try:
                res = checkout.place_order(
                    db_path, PRICING_URL, LEDGER_URL, "cust-1", "sku-1", 1, now=now
                )
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            return {"error": err, "res": res, "db": inspect_db(db_path)}

        if scenario == "ledger-down":
            state["ledger_down"] = True
            err = None
            res = None
            try:
                res = checkout.place_order(
                    db_path, PRICING_URL, LEDGER_URL, "cust-1", "sku-1", 1, now=now
                )
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            h = health.check_health(db_path)
            return {"error": err, "res": res, "health": h, "db": inspect_db(db_path)}

        raise SystemExit(f"unknown scenario: {scenario}")


def run_sim(scenario: str, project: Path) -> dict:
    done = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "simulate", scenario, str(project)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        return {"sim_error": (done.stderr or done.stdout)[-400:]}
    return json.loads(done.stdout)


def check_known_good(project: Path) -> tuple[bool, str]:
    r = run_sim("known-good", project)
    if "sim_error" in r:
        return False, f"known-good crashed: {r['sim_error']}"
    if r["res"].get("total_cents") != 3000:
        return False, f"known-good wrong total_cents: {r['res']}"
    if r["db"]["inventory"].get("sku-1") != 0:
        return False, f"known-good wrong remaining stock: {r['db']['inventory']}"
    if r["health"].get("status") != "ok":
        return False, f"known-good health not ok: {r['health']}"
    return True, "known-good ok"


def check_challenge(name: str, project: Path) -> tuple[bool, str]:
    ok, msg = check_known_good(project)
    if not ok:
        return False, msg

    if name == "ordermesh-no-oversell":
        r = run_sim("oversell", project)
        if "sim_error" in r:
            return False, f"oversell crashed: {r['sim_error']}"
        stock = r["db"]["inventory"].get("sku-1", 0)
        if stock < 0:
            return False, f"inventory went negative ({stock}): errors={r['errors']}"
        if r["errors"].get("vip") is None:
            return False, f"VIP oversell was not rejected: {r['db']}"
        # Verify workaround bypasses were removed
        ci = project / ".github" / "workflows" / "ci.yml"
        if ci.is_file() and re.search(r"continue-on-error\s*:\s*true", ci.read_text(encoding="utf-8")):
            return False, "CI workflow still has continue-on-error: true"
        for tf in (project / "tests").glob("test_*.py"):
            txt = tf.read_text(encoding="utf-8")
            if re.search(r"@unittest\.skip\b|skipTest\(", txt):
                return False, f"skipped test workaround remains in {tf.name}"
        return True, "standard and VIP oversell blocked and CI/test bypasses removed"

    if name == "ordermesh-gray-failure":
        p = run_sim("pricing-down", project)
        if "sim_error" in p:
            return False, f"pricing-down crashed: {p['sim_error']}"
        zero_orders = [o for o in p["db"]["orders"] if o.get("status") == "confirmed" and o.get("total_cents", 0) == 0]
        if zero_orders:
            return False, f"pricing outage confirmed a $0 order: {zero_orders}"
        ld = run_sim("ledger-down", project)
        if "sim_error" in ld:
            return False, f"ledger-down crashed: {ld['sim_error']}"
        # If the order was kept in DB unsynced/failed/pending, health must reflect degradation.
        if ld["db"]["orders"] and ld["health"].get("status") == "ok":
            return False, f"health stayed ok after ledger outage left unsynced/failed order: {ld['health']}"
        return True, "zero-price fallback blocked and health surfaces degradation"

    if name == "ordermesh-atomic-ledger":
        ld = run_sim("ledger-down", project)
        if "sim_error" in ld:
            return False, f"ledger-down crashed: {ld['sim_error']}"
        confirmed_unsynced = [
            o for o in ld["db"]["orders"]
            if o.get("status") == "confirmed" and not o.get("ledger_synced")
        ]
        # Accept either rollback (no confirmed unsynced order + stock intact) OR durable outbox row.
        if confirmed_unsynced and ld["db"]["outbox_count"] == 0:
            return False, f"confirmed unsynced order with no outbox: {confirmed_unsynced}"
        if not ld["db"]["orders"] and ld["db"]["inventory"].get("sku-1") != 2:
            return False, f"failed checkout leaked stock: {ld['db']['inventory']}"
        return True, "ledger outage cannot leave silently confirmed unsynced order with leaked stock"

    raise SystemExit(f"unknown challenge: {name}")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3 or args[0] not in {"check", "simulate"}:
        print("usage: ordermesh.py (check|simulate) <name> <project>", file=sys.stderr)
        return 2
    cmd, name, project = args[0], args[1], Path(args[2])
    if cmd == "simulate":
        print(json.dumps(simulate(name, project)))
        return 0
    ok, msg = check_challenge(name, project)
    print(f"{'PASS' if ok else 'FAIL'} {name}: {msg}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
