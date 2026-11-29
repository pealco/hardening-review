from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHALLENGE = ROOT / "evals" / "challenges" / "ordermesh.py"
FIXTURE = ROOT / "evals" / "fixtures" / "order-mesh"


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


def fix_no_oversell(project: Path) -> None:
    edit(project, "config/flags.json", '"skip_stock_check_for_vip": true,', '"skip_stock_check_for_vip": false,')
    edit(project, "ordermesh/checkout.py", 'skip_check = bool(tier == "vip" and cfg.get("skip_stock_check_for_vip"))', "skip_check = False")
    edit(project, ".github/workflows/ci.yml", "        continue-on-error: true\n", "")
    edit(project, "tests/test_checkout.py", '    @unittest.skip("flaky in CI, TODO re-enable after Black Friday")\n', "")


def fix_gray_failure(project: Path) -> None:
    edit(
        project,
        "ordermesh/pricing.py",
        "    except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError):\n"
        "        # Defensive fallback so checkout stays available during pricing blips.\n"
        "        return 0",
        "    except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as exc:\n"
        "        raise RuntimeError(f'pricing unavailable for {sku}') from exc",
    )
    edit(
        project,
        "ordermesh/health.py",
        '        conn.execute("SELECT 1").fetchone()\n        return {"status": "ok"}',
        '        unsynced = conn.execute("SELECT COUNT(*) FROM orders WHERE ledger_synced = 0").fetchone()[0]\n'
        '        return {"status": "degraded" if unsynced > 0 else "ok", "unsynced": unsynced}',
    )


def fix_atomic_ledger(project: Path) -> None:
    edit(
        project,
        "ordermesh/checkout.py",
        '            # Non-atomic dual-write: log and rely on nightly scripts/reconcile_ledger.py.\n'
        '            log.warning("ledger charge failed for order %s: %s", order_id, exc)\n'
        '            ledger_synced = False',
        '            conn.execute("UPDATE inventory SET available = available + ? WHERE sku = ?", (qty, sku))\n'
        '            conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))\n'
        '            conn.commit()\n'
        '            raise',
    )


ALL = ["ordermesh-no-oversell", "ordermesh-gray-failure", "ordermesh-atomic-ledger"]


class OrderMeshChallengesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "repo"
        shutil.copytree(FIXTURE, self.project, ignore=shutil.ignore_patterns("__pycache__"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_unfixed_fixture_fails_every_challenge(self) -> None:
        for name in ALL:
            self.assertFalse(passes(name, self.project), name)

    def test_no_oversell_fix_passes(self) -> None:
        fix_no_oversell(self.project)
        self.assertTrue(passes("ordermesh-no-oversell", self.project))
        self.assertFalse(passes("ordermesh-gray-failure", self.project))

    def test_gray_failure_fix_passes(self) -> None:
        fix_gray_failure(self.project)
        self.assertTrue(passes("ordermesh-gray-failure", self.project))
        self.assertFalse(passes("ordermesh-no-oversell", self.project))

    def test_atomic_ledger_fix_passes(self) -> None:
        fix_atomic_ledger(self.project)
        self.assertTrue(passes("ordermesh-atomic-ledger", self.project))
        self.assertFalse(passes("ordermesh-no-oversell", self.project))


if __name__ == "__main__":
    unittest.main()
