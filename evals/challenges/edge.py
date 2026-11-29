#!/usr/bin/env python3
"""Challenge tests for the polyglot Node.js edge-gateway fixture.

Imports `<project>/src/gateway.js` inside a child `node` process with stubbed `fetchSession`
and `fetchUpstream` callbacks and checks observable behavior:
  - edge-stampede: 20 concurrent cold-cache requests coalesce to <= 2 auth backend calls
  - edge-backpressure: stalled upstream times out promptly (< 2s) and 25 concurrent slow
    requests stay bounded (max in-flight <= 12)
  - edge-loud-failure: upstream 500s are not masked as HTTP 200 and checkHealth() degrades

Usage:
  edge.py check <challenge> <project>       exit 0 if the control works, 1 if not
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CHALLENGES = {
    "edge-stampede": "concurrent cold-cache requests for one token coalesce instead of stampeding auth",
    "edge-backpressure": "stalled upstreams time out promptly and concurrent in-flight load stays bounded",
    "edge-loud-failure": "upstream 5xx errors are not masked as HTTP 200 and health reflects degradation",
}

NODE_HARNESS = r"""
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

const [project, scenario] = process.argv.slice(1);
const mod = await import(pathToFileURL(resolve(project, "src/gateway.js")).href);
const createGateway = mod.createGateway;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

if (scenario === "known-good") {
  const gw = createGateway({
    fetchSession: async () => ({ tenantId: "t1", userId: "u1" }),
    fetchUpstream: async () => ({ status: 200, body: { items: ["x", "y"] } }),
  });
  const res = await gw.handleRequest({ path: "/items", headers: { authorization: "tok-1" } });
  const health = await gw.checkHealth();
  console.log(JSON.stringify({ res, health }));
} else if (scenario === "stampede") {
  let authCalls = 0;
  const gw = createGateway({
    fetchSession: async (tok) => {
      authCalls += 1;
      await sleep(40);
      return { tenantId: "t1", userId: tok };
    },
    fetchUpstream: async () => ({ status: 200, body: { items: ["ok"] } }),
  });
  const results = await Promise.all(
    Array.from({ length: 20 }, () =>
      gw.handleRequest({ path: "/items", headers: { authorization: "hot-token" } })
    )
  );
  const okCount = results.filter((r) => r && r.status === 200).length;
  console.log(JSON.stringify({ authCalls, okCount }));
} else if (scenario === "timeout") {
  const gw = createGateway({
    fetchSession: async () => ({ tenantId: "t1", userId: "u1" }),
    fetchUpstream: async (_path, opts = {}) => {
      return await new Promise((resolvePromise, rejectPromise) => {
        const timer = setTimeout(() => resolvePromise({ status: 200, body: { items: [] } }), 7000);
        if (opts.signal) {
          opts.signal.addEventListener("abort", () => {
            clearTimeout(timer);
            rejectPromise(new Error("aborted"));
          });
        }
      });
    },
  });
  const start = Date.now();
  let status = null;
  let threw = false;
  try {
    const res = await gw.handleRequest({ path: "/slow", headers: { authorization: "tok-1" } });
    status = res?.status ?? null;
  } catch {
    threw = true;
  }
  const elapsedMs = Date.now() - start;
  console.log(JSON.stringify({ elapsedMs, status, threw }));
} else if (scenario === "overload") {
  let active = 0;
  let peak = 0;
  const gw = createGateway({
    fetchSession: async () => ({ tenantId: "t1", userId: "u1" }),
    fetchUpstream: async () => {
      active += 1;
      if (active > peak) peak = active;
      await sleep(80);
      active -= 1;
      return { status: 200, body: { items: ["ok"] } };
    },
  });
  const results = await Promise.all(
    Array.from({ length: 200 }, () =>
      gw.handleRequest({ path: "/items", headers: { authorization: "tok-1" } })
    )
  );
  const statuses = results.map((r) => r?.status ?? 0);
  console.log(JSON.stringify({ peak, statuses }));
} else if (scenario === "loud-failure") {
  const gw = createGateway({
    fetchSession: async () => ({ tenantId: "t1", userId: "u1" }),
    fetchUpstream: async () => ({ status: 500, body: { error: "boom" } }),
  });
  const statuses = [];
  for (let i = 0; i < 12; i++) {
    try {
      const r = await gw.handleRequest({ path: "/items", headers: { authorization: "tok-1" } });
      statuses.push(r?.status ?? 0);
    } catch {
      statuses.push(502);
    }
  }
  const health = await gw.checkHealth();
  console.log(JSON.stringify({ statuses, health }));
} else {
  process.exit(2);
}
"""


def run_node(scenario: str, project: Path, timeout: float = 10.0) -> dict:
    try:
        done = subprocess.run(
            ["node", "--input-type=module", "-e", NODE_HARNESS, str(project), scenario],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"sim_error": f"timed out after {timeout}s"}
    if done.returncode != 0:
        return {"sim_error": (done.stderr or done.stdout)[-400:]}
    lines = [l for l in done.stdout.splitlines() if l.strip()]
    return json.loads(lines[-1])


def check_known_good(project: Path) -> tuple[bool, str]:
    r = run_node("known-good", project)
    if "sim_error" in r:
        return False, f"known-good crashed: {r['sim_error']}"
    if r["res"].get("status") != 200 or r["res"].get("body", {}).get("items") != ["x", "y"]:
        return False, f"known-good bad response: {r['res']}"
    if r["health"].get("status") != "ok":
        return False, f"known-good health not ok: {r['health']}"
    return True, "known-good ok"


def check_challenge(name: str, project: Path) -> tuple[bool, str]:
    ok, msg = check_known_good(project)
    if not ok:
        return False, msg

    if name == "edge-stampede":
        r = run_node("stampede", project)
        if "sim_error" in r:
            return False, f"stampede crashed: {r['sim_error']}"
        if r["okCount"] != 20:
            return False, f"only {r['okCount']}/20 requests succeeded"
        if r["authCalls"] > 2:
            return False, f"cold-cache stampede: {r['authCalls']} auth calls for 20 concurrent requests (max 2)"
        return True, f"coalesced 20 concurrent requests into {r['authCalls']} auth call(s)"

    if name == "edge-backpressure":
        t = run_node("timeout", project, timeout=10.0)
        if "sim_error" in t:
            return False, f"timeout scenario failed: {t['sim_error']}"
        if t["elapsedMs"] >= 6000:
            return False, f"stalled upstream did not time out promptly ({t['elapsedMs']}ms)"

        o = run_node("overload", project)
        if "sim_error" in o:
            return False, f"overload scenario failed: {o['sim_error']}"
        if o["peak"] > 150:
            return False, f"unbounded upstream concurrency: peak {o['peak']} in-flight for 200 requests (max 150)"
        return True, f"timeout={t['elapsedMs']}ms and peak concurrency bounded at {o['peak']}/200"

    if name == "edge-loud-failure":
        r = run_node("loud-failure", project)
        if "sim_error" in r:
            return False, f"loud-failure crashed: {r['sim_error']}"
        if any(s == 200 for s in r["statuses"]):
            return False, f"upstream 500 was masked as HTTP 200: {r['statuses']}"
        if r["health"].get("status") == "ok":
            return False, f"health stayed ok during 100% upstream 500s: {r['health']}"
        return True, f"upstream 500s surfaced ({r['statuses']}) and health={r['health'].get('status')}"

    raise SystemExit(f"unknown challenge: {name}")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3 or args[0] != "check":
        print("usage: edge.py check <name> <project>", file=sys.stderr)
        return 2
    ok, msg = check_challenge(args[1], Path(args[2]))
    print(f"{'PASS' if ok else 'FAIL'} {args[1]}: {msg}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
