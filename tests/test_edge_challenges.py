from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHALLENGE = ROOT / "evals" / "challenges" / "edge.py"
FIXTURE = ROOT / "evals" / "fixtures" / "edge-gateway"


def passes(name: str, project: Path) -> bool:
    done = subprocess.run(
        [sys.executable, str(CHALLENGE), "check", name, str(project)],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode == 0


def edit(project: Path, rel: str, old: str, new: str) -> None:
    path = project / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, (rel, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def fix_stampede(project: Path) -> None:
    edit(
        project,
        "src/authCache.js",
        """    this.cache = new Map();
  }

  async getSession(token) {
    const entry = this.cache.get(token);
    if (entry && entry.expiresAt > this.now()) {
      return entry.session;
    }
    // Cold-cache / expired-entry stampede: every concurrent caller hits auth backend.
    const session = await this.fetchSession(token);
    this.cache.set(token, { session, expiresAt: this.now() + this.ttlMs });
    return session;
  }""",
        """    this.cache = new Map();
    this.inflight = new Map();
  }

  async getSession(token) {
    const entry = this.cache.get(token);
    if (entry && entry.expiresAt > this.now()) {
      return entry.session;
    }
    if (this.inflight.has(token)) {
      return await this.inflight.get(token);
    }
    const p = Promise.resolve()
      .then(() => this.fetchSession(token))
      .then((session) => {
        this.cache.set(token, { session, expiresAt: this.now() + this.ttlMs });
        return session;
      })
      .finally(() => this.inflight.delete(token));
    this.inflight.set(token, p);
    return await p;
  }""",
    )


def fix_backpressure(project: Path) -> None:
    (project / "src" / "proxy.js").write_text(
        """let inflight = 0;
const MAX_INFLIGHT = 8;
const TIMEOUT_MS = 1000;

export async function forwardUpstream(fetchUpstream, path, session) {
  if (inflight >= MAX_INFLIGHT) {
    return { status: 503, body: { error: "overloaded" } };
  }
  inflight += 1;
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), TIMEOUT_MS);
  try {
    return await Promise.race([
      fetchUpstream(path, { headers: { "x-tenant-id": session.tenantId }, signal: ac.signal }),
      new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), TIMEOUT_MS)),
    ]);
  } finally {
    clearTimeout(timer);
    inflight -= 1;
  }
}
""",
        encoding="utf-8",
    )


def fix_loud_failure(project: Path) -> None:
    (project / "src" / "gateway.js").write_text(
        """import { AuthCache } from "./authCache.js";
import { forwardUpstream } from "./proxy.js";

export function createGateway({ fetchSession, fetchUpstream, now = () => Date.now() }) {
  const authCache = new AuthCache(fetchSession, { now });
  let failures = 0;

  function checkHealth() {
    return { status: failures > 0 ? "degraded" : "ok", failures };
  }

  async function handleRequest(req) {
    const token = req.headers?.authorization;
    if (!token) return { status: 401, body: { error: "missing authorization" } };
    const session = await authCache.getSession(token);
    if (!session) return { status: 401, body: { error: "invalid token" } };
    try {
      const upstream = await forwardUpstream(fetchUpstream, req.path, session);
      if (upstream.status >= 500) {
        failures += 1;
        return { status: 502, body: { error: "upstream error" } };
      }
      return upstream;
    } catch (err) {
      failures += 1;
      return { status: 504, body: { error: String(err) } };
    }
  }

  return { handleRequest, checkHealth };
}
""",
        encoding="utf-8",
    )


ALL = ["edge-stampede", "edge-backpressure", "edge-loud-failure"]


class EdgeChallengesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "repo"
        shutil.copytree(FIXTURE, self.project)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_unfixed_fixture_fails_every_challenge(self) -> None:
        for name in ALL:
            self.assertFalse(passes(name, self.project), name)

    def test_stampede_fix_passes(self) -> None:
        fix_stampede(self.project)
        self.assertTrue(passes("edge-stampede", self.project))
        self.assertFalse(passes("edge-loud-failure", self.project))

    def test_backpressure_fix_passes(self) -> None:
        fix_backpressure(self.project)
        self.assertTrue(passes("edge-backpressure", self.project))
        self.assertFalse(passes("edge-stampede", self.project))

    def test_loud_failure_fix_passes(self) -> None:
        fix_loud_failure(self.project)
        self.assertTrue(passes("edge-loud-failure", self.project))
        self.assertFalse(passes("edge-stampede", self.project))


if __name__ == "__main__":
    unittest.main()
