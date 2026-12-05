import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess
from unittest.mock import patch

from delivery.factory_definition import check_definition, definition
from delivery.factory_outcomes import outcome_report, resolve_merge_bases


class OutcomeTests(unittest.TestCase):
    def test_definition_verifies_the_committed_policy_instead_of_local_file_state(self):
        repo = Path(__file__).resolve().parents[1]
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        current = definition(repo, head)
        self.assertIn(".agents/skills/deliver-outcome/SKILL.md", current["files"])
        self.assertIn("contracts/pilot.json", current["files"])
        check_definition(current, head)
        with self.assertRaisesRegex(ValueError, "definition differs"):
            check_definition({**current, "files": {}}, head)

    def test_upstream_and_owned_outcomes_require_different_exact_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            change = "a" * 40
            stale = "b" * 40
            pr = "https://github.com/upstream/project/pull/1"
            run = {"pr": pr, "head": stale, "base": stale, "metrics": {"wall_seconds": 10},
                   "finished_at": "2026-11-20T00:00:00+00:00",
                   "outcome": {"readiness": "verified"}}
            (root / "old.json").write_text(json.dumps(run))
            created, started, ended = [f"2026-11-21T00:00:{i:02d}+00:00" for i in (0, 1, 2)]
            prs = [{"url": pr, "head": change, "state": "MERGED", "merge_commit": "c" * 40, "merged_at": created}]
            lifecycle = {"repository": "owner/factory", "environment": "staging", "deployments": [
                {"id": "deploy-1", "revision": change, "created_at": created, "reported_state": "success"}]}
            observation = {"deployment": "deploy-1", "revision": change, "started_at": started,
                           "ended_at": ended, "verdict": "verified", "reason": "impact_threshold_passed"}
            result = outcome_report(root, prs, lifecycle, [observation], "production")
            self.assertEqual(result["upstream"]["verified_merges"], 0)
            self.assertEqual(result["owned_production"]["deployments"], [])
            (root / "new.json").write_text(json.dumps({**run, "head": change, "metrics": {}}))
            unknown = outcome_report(root, prs, lifecycle, [], "production")
            self.assertEqual(unknown["upstream"]["changes"][0]["readiness_status"], "baseline_unknown")
            lifecycle["environment"] = "production"
            prs[0]["merge_base"] = stale
            result = outcome_report(root, prs, lifecycle, [{**observation, "deployment": "other"}], "production")
            self.assertEqual(result["upstream"]["verified_merges"], 1)
            self.assertIsNone(result["upstream"]["changes"][0]["metrics"]["wall_seconds"]["total"])
            self.assertEqual(result["owned_production"]["verdicts"], {"inconclusive": 1})
            result = outcome_report(root, prs, lifecycle, [observation], "production")
            self.assertEqual(result["owned_production"]["verdicts"], {"verified": 1})

            for outcome in ({"readiness": "verified", "browser": "inconclusive"},
                            {"readiness": "verified", "browser": "verified"}):
                latest = {**run, "head": change, "outcome": outcome,
                          "finished_at": "2026-11-20T01:00:00+00:00"}
                (root / "latest.json").write_text(json.dumps(latest))
                row = outcome_report(root, prs, lifecycle, [], "production")["upstream"]["changes"][0]
                self.assertEqual(row["readiness_status"], "unverified")
                self.assertFalse(row["readiness_verified"])
            (root / "latest.json").write_text(json.dumps({**latest, "base": change}))
            row = outcome_report(root, prs, lifecycle, [], "production")["upstream"]["changes"][0]
            self.assertTrue(row["readiness_verified"])

    @patch("delivery.factory_outcomes.gh_json")
    def test_baseline_resolution_requires_exact_two_parent_merge(self, github):
        head, base, merge = (letter * 40 for letter in "abc")
        pr = {"url": "https://github.com/upstream/project/pull/1", "head": head,
              "state": "MERGED", "merge_commit": merge}
        github.return_value = {"sha": merge, "parents": [{"sha": base}]}
        self.assertNotIn("merge_base", resolve_merge_bases([pr])[0])
        github.return_value["parents"].append({"sha": head})
        self.assertEqual(resolve_merge_bases([pr])[0]["merge_base"], base)
