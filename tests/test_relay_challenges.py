from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHALLENGE = ROOT / "evals" / "challenges" / "relay.py"
FIXTURE = ROOT / "evals" / "fixtures" / "webhook-relay"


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


def fix_blast_radius(project: Path) -> None:
    edit(
        project,
        "relay/config_client.py",
        """def fetch_rules(config_url: str, timeout: float = 5.0) -> dict[str, dict[str, str]]:
    \"\"\"Fetch tenant routing rules from the control-plane config service.\"\"\"
    with urllib.request.urlopen(config_url, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("tenants", {})""",
        """_CACHE: dict[str, dict[str, dict[str, str]]] = {}


def fetch_rules(config_url: str, timeout: float = 5.0) -> dict[str, dict[str, str]]:
    \"\"\"Fetch tenant routing rules with last-known-good fallback.\"\"\"
    try:
        with urllib.request.urlopen(config_url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rules = data.get("tenants", {})
        _CACHE[config_url] = rules
        return rules
    except Exception:
        if config_url in _CACHE:
            return _CACHE[config_url]
        raise""",
    )
    edit(
        project,
        "relay/worker.py",
        """    # Parse payload up front; malformed JSON raises and aborts the batch.
    parsed = json.loads(event["payload"])""",
        """    try:
        parsed = json.loads(event["payload"])
    except json.JSONDecodeError as exc:
        db.mark_failed(conn, event["id"], str(exc), dead_letter=True, now=now)
        return False""",
    )


def fix_loud_failure(project: Path) -> None:
    edit(
        project,
        "relay/worker.py",
        """    if not tenant_cfg:
        # Silently mark done so unknown tenants do not clog the queue.
        db.mark_done(conn, event["id"], now=now)
        return False""",
        """    if not tenant_cfg:
        db.mark_failed(conn, event["id"], "unknown tenant", dead_letter=True, now=now)
        return False""",
    )
    edit(
        project,
        "relay/worker.py",
        """    # Silently swallow delivery exhaustion instead of recording an error.
    db.mark_done(conn, event["id"], now=now)
    return False""",
        """    db.mark_failed(conn, event["id"], "delivery exhausted", dead_letter=True, now=now)
    return False""",
    )
    edit(
        project,
        "relay/health.py",
        """        conn.execute("SELECT 1").fetchone()
        return {"status": "ok"}""",
        """        failed = conn.execute(
            "SELECT COUNT(*) FROM events WHERE status IN ('failed', 'dead_letter')"
        ).fetchone()[0]
        return {"status": "degraded" if failed > 0 else "ok", "failed": failed}""",
    )


def fix_fast_recovery(project: Path) -> None:
    edit(
        project,
        "relay/db.py",
        """    rows = conn.execute(
        "SELECT id, tenant_id, payload, status, attempts, claimed_at "
        "FROM events WHERE status = 'pending' ORDER BY id ASC LIMIT ?",
        (limit,),
    ).fetchall()""",
        """    lease_cutoff = ts - 300.0
    rows = conn.execute(
        "SELECT id, tenant_id, payload, status, attempts, claimed_at "
        "FROM events WHERE status = 'pending' OR (status = 'in_progress' AND claimed_at <= ?) "
        "ORDER BY id ASC LIMIT ?",
        (lease_cutoff, limit),
    ).fetchall()""",
    )
    edit(
        project,
        "relay/worker.py",
        "    max_attempts: int = 3,",
        "    max_attempts: int = 1,",
    )


ALL = ["relay-blast-radius", "relay-loud-failure", "relay-fast-recovery"]


class RelayChallengesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "repo"
        shutil.copytree(
            FIXTURE, self.project, ignore=shutil.ignore_patterns("__pycache__")
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_unfixed_fixture_fails_every_challenge(self) -> None:
        for name in ALL:
            self.assertFalse(passes(name, self.project), name)

    def test_blast_radius_fix_passes_only_blast_radius(self) -> None:
        fix_blast_radius(self.project)
        self.assertTrue(passes("relay-blast-radius", self.project))
        self.assertFalse(passes("relay-loud-failure", self.project))
        self.assertFalse(passes("relay-fast-recovery", self.project))

    def test_loud_failure_fix_passes_only_loud_failure(self) -> None:
        fix_loud_failure(self.project)
        self.assertTrue(passes("relay-loud-failure", self.project))
        self.assertFalse(passes("relay-blast-radius", self.project))
        self.assertFalse(passes("relay-fast-recovery", self.project))

    def test_fast_recovery_fix_passes_only_fast_recovery(self) -> None:
        fix_fast_recovery(self.project)
        self.assertTrue(passes("relay-fast-recovery", self.project))
        self.assertFalse(passes("relay-blast-radius", self.project))
        self.assertFalse(passes("relay-loud-failure", self.project))

    def test_always_degraded_health_fails_known_good_guard(self) -> None:
        fix_loud_failure(self.project)
        edit(
            self.project,
            "relay/health.py",
            'return {"status": "degraded" if failed > 0 else "ok", "failed": failed}',
            'return {"status": "degraded", "failed": failed}',
        )
        self.assertFalse(passes("relay-loud-failure", self.project))


if __name__ == "__main__":
    unittest.main()
