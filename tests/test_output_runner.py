"""one_run must carry the agent's patch and the check details into the saved result, so a run
can be regraded without paying for the agent again."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
import run_output_evals as out


class OutputRunnerTest(unittest.TestCase):
    def test_patch_and_details_reach_the_result(self) -> None:
        case = {
            "id": "fake", "mode": "implementation", "fixture": "backup-retention", "gold": None,
            "prompt": "x", "checks": ["tests_changed", "fails_on_original"], "assertions": ["a"], "method": [],
        }  # fmt: skip

        def fake_agent(case, project, with_skill, model, budget):
            (project / "tests" / "test_new.py").write_text(
                "import unittest\nfrom retention.policy import keep_set\n\n\n"
                "class T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(set(), keep_set([], None))\n",
                encoding="utf-8",
            )
            return {"error": None, "final_text": "done", "tools": [], "cost": 0.0}

        def fake_grader(case, project, run, model):
            out.git(project, "add", "-A")
            run["patch"] = out.git(project, "diff", "--cached", "HEAD")
            return [{"assertion": "a", "verdict": "PASS", "evidence": "x"}]

        args = argparse.Namespace(
            skill_dir=None, model="m", budget=1.0, grader_model="g"
        )
        with (
            mock.patch.object(out, "run_agent", fake_agent),
            mock.patch.object(out, "grade_assertions", fake_grader),
        ):
            result = out.one_run((case, False, 0), args, "skill")

        self.assertIn("tests/test_new.py", result["patch"])
        self.assertTrue(result["checks"]["tests_changed"])
        self.assertIn("fails_on_original", result["fail_before_detail"])

    def test_compare_runs_reports_improvements_regressions_and_cost(self) -> None:
        cases = [
            {
                "id": "e1",
                "checks": ["c1", "c2"],
                "assertions": ["a1"],
                "method": [],
            }
        ]
        base = [
            {
                "eval": "e1",
                "config": "with_skill",
                "error": None,
                "cost": 1.0,
                "tokens": 1000,
                "checks": {"c1": False, "c2": True},
                "assertions": [{"assertion": "a1", "verdict": "PASS"}],
            }
        ]
        cand = [
            {
                "eval": "e1",
                "config": "with_skill",
                "error": None,
                "cost": 1.25,
                "tokens": 1500,
                "checks": {"c1": True, "c2": False},
                "assertions": [{"assertion": "a1", "verdict": "PASS"}],
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            bdir, cdir = Path(tmp) / "base", Path(tmp) / "cand"
            bdir.mkdir()
            cdir.mkdir()
            (bdir / "results.json").write_text(json.dumps(base), encoding="utf-8")
            (cdir / "results.json").write_text(json.dumps(cand), encoding="utf-8")
            diff = out.compare_runs(bdir, cdir, cases)

        self.assertEqual(["c1"], [e["item"] for e in diff["improved"]])
        self.assertEqual(["c2"], [e["item"] for e in diff["regressed"]])
        self.assertAlmostEqual(1.0, diff["baseline"]["mean_cost"])
        self.assertAlmostEqual(1.25, diff["candidate"]["mean_cost"])


if __name__ == "__main__":
    unittest.main()
