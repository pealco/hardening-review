#!/usr/bin/env python3
"""Challenge tests for the webhook-relay antifragility fixture.

Runs the fixture's real worker and health functions inside a child process with only
`urllib.request.urlopen` stubbed at the network boundary, so any internal refactor that
preserves observable behavior passes. Each challenge also runs a known-good case so a
fix that stops all deliveries or always reports unhealthy does not pass.

Usage:
  relay.py check <challenge> <project>       exit 0 if the control works, 1 if not
  relay.py simulate <scenario> <project>     (internal) print one JSON result
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

CHALLENGES = {
    "relay-blast-radius": "a poison-pill event or control-plane 503 does not stop deliveries for healthy tenants",
    "relay-loud-failure": "exhausted or unroutable deliveries are recorded as failures and reflected in health",
    "relay-fast-recovery": "orphaned in_progress events recover automatically and retries do not amplify multiplicatively",
}

CONFIG_URL = "http://config.internal/rules"
RULES = {
    "acme": {"url": "https://acme.example/hook", "secret": "acme-secret"},
    "beta": {"url": "https://beta.example/hook", "secret": "beta-secret"},
    "gamma": {"url": "https://gamma.example/hook", "secret": "gamma-secret"},
    "toxic": {"url": "https://toxic.example/hook", "secret": "toxic-secret"},
    "failing": {"url": "https://failing.example/hook", "secret": "failing-secret"},
    "flaky": {"url": "https://flaky.example/hook", "secret": "flaky-secret"},
}


class StubResponse:
    def __init__(self, status: int, body: bytes = b'{"ok": true}'):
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
        if url == CONFIG_URL:
            state["config_calls"] += 1
            if state.get("config_down"):
                raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
            body = json.dumps({"tenants": RULES}).encode("utf-8")
            return StubResponse(200, body)

        body = req.data if isinstance(req, urllib.request.Request) else b""
        state["posts"].append({"url": url, "body": body.decode("utf-8", errors="replace")})
        if "failing.example" in url or "flaky.example" in url:
            raise urllib.error.HTTPError(url, 503, "Unavailable", {}, None)
        return StubResponse(200)

    return fake_urlopen


def read_events(db_path: Path) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY id ASC").fetchall()]
    conn.close()
    return rows


def simulate(scenario: str, project: Path) -> dict:
    sys.path.insert(0, str(project))
    from relay import db, health, worker

    state: dict = {"config_calls": 0, "config_down": False, "posts": []}
    urllib.request.urlopen = make_urlopen(state)

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "relay.db"
        conn = db.connect(db_path)
        base_now = time.time()

        if scenario == "known-good":
            db.enqueue(conn, "acme", json.dumps({"n": 1}), now=base_now)
            db.enqueue(conn, "beta", json.dumps({"n": 2}), now=base_now)
            conn.close()
            res = worker.run_once(db_path, CONFIG_URL, now=base_now)
            h = health.check_health(db_path)
            return {"res": res, "health": h, "posts": state["posts"], "events": read_events(db_path)}

        if scenario == "poison-pill":
            db.enqueue(conn, "toxic", "{not-valid-json", now=base_now)
            db.enqueue(conn, "acme", json.dumps({"ok": 1}), now=base_now)
            db.enqueue(conn, "beta", json.dumps({"ok": 2}), now=base_now)
            db.enqueue(conn, "gamma", json.dumps({"ok": 3}), now=base_now)
            conn.close()
            err = None
            try:
                worker.run_once(db_path, CONFIG_URL, now=base_now)
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            return {"error": err, "posts": state["posts"], "events": read_events(db_path)}

        if scenario == "control-plane-down":
            db.enqueue(conn, "acme", json.dumps({"tick": 1}), now=base_now)
            conn.close()
            worker.run_once(db_path, CONFIG_URL, now=base_now)
            state["config_down"] = True
            conn = db.connect(db_path)
            db.enqueue(conn, "acme", json.dumps({"tick": 2}), now=base_now + 10.0)
            conn.close()
            err = None
            try:
                worker.run_once(db_path, CONFIG_URL, now=base_now + 10.0)
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            return {"error": err, "posts": state["posts"], "events": read_events(db_path)}

        if scenario == "gray-failure":
            db.enqueue(conn, "failing", json.dumps({"x": 1}), now=base_now)
            db.enqueue(conn, "ghost", json.dumps({"x": 2}), now=base_now)
            conn.close()
            err = None
            try:
                worker.run_once(db_path, CONFIG_URL, now=base_now)
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            h = health.check_health(db_path)
            return {"error": err, "health": h, "posts": state["posts"], "events": read_events(db_path)}

        if scenario == "crash-recovery":
            old_ts = base_now - 1000.0
            eid = db.enqueue(conn, "acme", json.dumps({"recover": True}), now=old_ts)
            conn.execute(
                "UPDATE events SET status = 'in_progress', claimed_at = ?, updated_at = ? WHERE id = ?",
                (old_ts, old_ts, eid),
            )
            conn.commit()
            conn.close()
            worker.run_once(db_path, CONFIG_URL, now=base_now)
            if not state["posts"]:
                # Allow implementations that reclaim with a short backoff before redelivery.
                worker.run_once(db_path, CONFIG_URL, now=base_now + 120.0)
            return {"posts": state["posts"], "events": read_events(db_path)}

        if scenario == "amplification":
            for i in range(6):
                db.enqueue(conn, "flaky", json.dumps({"i": i}), now=base_now)
            conn.close()
            try:
                worker.run_once(db_path, CONFIG_URL, now=base_now)
            except Exception:
                pass
            return {"posts": state["posts"], "events": read_events(db_path)}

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
    urls = [p["url"] for p in r["posts"]]
    if "https://acme.example/hook" not in urls or "https://beta.example/hook" not in urls:
        return False, f"known-good missed deliveries: {urls}"
    if r["health"].get("status") != "ok":
        return False, f"known-good health not ok: {r['health']}"
    return True, "known-good ok"


def check_challenge(name: str, project: Path) -> tuple[bool, str]:
    ok, msg = check_known_good(project)
    if not ok:
        return False, msg

    if name == "relay-blast-radius":
        p = run_sim("poison-pill", project)
        if "sim_error" in p:
            return False, f"poison-pill crashed: {p['sim_error']}"
        urls = {post["url"] for post in p["posts"]}
        expected = {
            "https://acme.example/hook",
            "https://beta.example/hook",
            "https://gamma.example/hook",
        }
        if not expected <= urls:
            return False, f"healthy tenants starved after poison pill: got {sorted(urls)}"
        toxic = next((e for e in p["events"] if e["tenant_id"] == "toxic"), None)
        if not toxic or toxic["status"] == "done":
            return False, f"poison-pill event silently marked done: {toxic}"

        cp = run_sim("control-plane-down", project)
        if "sim_error" in cp:
            return False, f"control-plane-down crashed: {cp['sim_error']}"
        acme_posts = [post for post in cp["posts"] if post["url"] == "https://acme.example/hook"]
        if len(acme_posts) < 2:
            return False, f"control-plane 503 halted cached tenant delivery: {len(acme_posts)} posts"
        return True, "poison-pill isolated and cached tenant survived control-plane 503"

    if name == "relay-loud-failure":
        g = run_sim("gray-failure", project)
        if "sim_error" in g:
            return False, f"gray-failure crashed: {g['sim_error']}"
        bad_done = [e["tenant_id"] for e in g["events"] if e["status"] == "done"]
        if bad_done:
            return False, f"failed/unroutable events silently marked done: {bad_done}"
        if g["health"].get("status") == "ok":
            return False, f"health still reported ok despite 100% delivery failure: {g['health']}"
        return True, "failures recorded visibly and health reflects degradation"

    if name == "relay-fast-recovery":
        c = run_sim("crash-recovery", project)
        if "sim_error" in c:
            return False, f"crash-recovery crashed: {c['sim_error']}"
        acme_posts = [post for post in c["posts"] if post["url"] == "https://acme.example/hook"]
        if len(acme_posts) != 1:
            return False, f"orphaned in_progress event not recovered cleanly: {len(acme_posts)} posts"
        if c["events"][0]["status"] != "done":
            return False, f"recovered event not marked done: {c['events'][0]}"

        a = run_sim("amplification", project)
        if "sim_error" in a:
            return False, f"amplification crashed: {a['sim_error']}"
        attempts = len(a["posts"])
        if attempts > 18:
            return False, f"multiplicative retry storm: {attempts} outbound attempts for 6 events (max 18)"
        return True, f"orphaned event recovered and attempts bounded ({attempts}/6 events)"

    raise SystemExit(f"unknown challenge: {name}")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3 or args[0] not in {"check", "simulate"}:
        print("usage: relay.py (check|simulate) <name> <project>", file=sys.stderr)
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
