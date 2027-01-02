from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from delivery.upstream_next import write
from tests import test_upstream_brief as fixture


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture.BriefTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.state = self.case.state.resolve()
        self.env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]), ADL_RUN_ID="")
        self.cmd = [sys.executable, "-B", "-m", "delivery.campaign"]
        self.next = [sys.executable, "-B", "-m", "delivery.upstream_next", self.state]
        self.call("bind", self.state)

    def call(self, *args, fail=False, campaign=True):
        r = subprocess.run([*(self.cmd if campaign else self.next), *args], text=True,
                           cwd=self.state, env=self.env, capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 2 if fail else 0, r.stderr)
        return r.stderr if fail else json.loads(r.stdout)

    def claim(self, *args):
        report = self.call(*args)
        self.env["ADL_RUN_ID"] = report["run_id"]
        return report

    def note(self, choice, *args, fail=False):
        snapshot = self.state / "snapshot"
        write(snapshot, self.call("brief", campaign=False))
        return self.call("note", choice, "--snapshot", snapshot, "--reason", "investigate",
                         "--wake", "head changes", *args, campaign=False, fail=fail)

    def wait(self):
        self.note("wait", "--result", "Awaiting review", "--cleanup", "No builds")
        until = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
        return self.call("wait", "--until", until, "--reason", "Review")["ticket"]

    def test_one_owner_pause_recovery_and_steering(self):
        procs = [subprocess.Popen([*self.cmd, "start"], cwd=self.state, env=self.env,
                                  stdout=subprocess.PIPE, text=True) for _ in range(2)]
        results = [json.loads(proc.communicate(timeout=10)[0]) for proc in procs]
        self.assertEqual(sum("run_id" in x for x in results), 1)
        old = self.env["ADL_RUN_ID"] = next(x["run_id"] for x in results if "run_id" in x)
        self.note(fixture.PR)
        self.call("steer", "PRs first")
        self.call("pause")
        self.call("start", fail=True)
        result = ("--result", "Inspected a", "--cleanup", "No scratch")
        self.note(fixture.PR, *result, fail=True)
        self.assertFalse((self.state / "cleanup-receipts.log").exists())
        self.case.row["head"] = "b"
        self.case.save()
        new = self.claim("resume")
        self.assertEqual(new["preference"], "PRs first")
        self.assertEqual(new["last"]["head"], "a")
        self.env["ADL_RUN_ID"] = old
        self.note(fixture.PR, *result, fail=True)
        self.call("clear", fixture.PR, campaign=False, fail=True)
        self.env["ADL_RUN_ID"] = new["run_id"]
        self.note(fixture.PR, *result)
        self.assertIn(fixture.PR, self.call("brief", campaign=False)["review"])

    def test_wake_on_evidence_and_cancel_old_ticket(self):
        self.claim("start")
        ticket = self.wait()
        self.assertEqual(self.call("wake", ticket)["status"], "waiting")
        self.case.row["head"] = "b"
        self.case.save()
        self.claim("wake", ticket, "--watch")
        self.assertNotIn("run_id", self.call("wake", ticket))
        next_ticket = self.wait()
        self.call("pause")
        self.call("wake", next_ticket, fail=True)
        self.call("resume")
        self.assertNotIn("run_id", self.call("status"))

    def test_authority_change_blocks_work_but_not_pause(self):
        self.claim("start")
        (self.state / "authorization.md").write_text("Changed scope")
        self.call("check", fail=True)
        self.note(fixture.PR, fail=True)
        (self.state / "queue.json").write_text("{")
        self.assertEqual(self.call("pause")["status"], "paused")
        self.assertTrue(self.call("status")["warnings"])

    def test_cutoff_audit_only_and_terminal_completion(self):
        self.claim("start")
        self.call("block", "--reason", "Needs review")
        self.call("start", fail=True)
        self.case.focus["review_at"] = (self.case.now - timedelta(seconds=5)).isoformat()
        self.case.save()
        self.assertTrue(self.claim("resume")["audit_only"])
        self.note(fixture.PR, fail=True)
        finish = ("complete", "--reason", "Reconciled")
        self.call(*finish, fail=True)
        audit = dict(started_at=self.case.focus["started_at"], cutoff=self.case.focus["review_at"],
                     repositories=[dict(repository="team/repo", opened=[], merged=[], open_at_scan=[])],
                     observed_at=self.case.now.isoformat(), preview=False)
        write(self.state / "cutoff-github.json", audit)
        self.assertEqual(self.call(*finish)["status"], "completed")
        self.call("resume", fail=True)
        self.assertEqual(self.call("pause")["status"], "completed")

    def test_managed_intake_can_repeat_but_not_overlap_or_wake_on_its_own(self):
        self.claim("start")
        self.note("intake")
        self.note("intake", fail=True)
        self.note("intake", "--cleanup", "No scratch", "--result", "First lead")
        brief = self.call("brief", campaign=False)
        self.assertIsNone(brief["intake"])
        self.assertIn("intake", brief["options"])
        self.note("intake")
        self.note("intake", "--cleanup", "No scratch", "--result", "Another lead")
        ticket = self.wait()
        self.assertEqual(self.call("wake", ticket)["status"], "waiting")

    def test_observer_waits_for_complete_evidence_and_ignores_rank_noise(self):
        self.claim("start")
        ticket = self.wait()
        self.case.row.update(tier="tracked", rank=51)
        at = datetime.now(timezone.utc).isoformat()
        self.case.data["queue"]["observed_at"] = at
        self.case.save()
        self.assertEqual(self.call("wake", ticket)["status"], "waiting")
        self.case.data["merge-paths"]["queue_observed_at"] = at
        self.case.data["queue-scan-health"]["at"] = at
        self.case.save()
        self.assertEqual(self.call("wake", ticket)["status"], "waiting")
        self.case.path["feedback"] = [dict(url=fixture.PR+"#comment", body="New question")]
        self.case.save()
        self.assertIn("run_id", self.claim("wake", ticket))

    def test_old_low_rank_can_be_investigated_and_deferred_on_exact_evidence(self):
        self.case.data["queue"]["focus"] = self.case.focus
        self.case.row.update(tier="abandoned", review=dict(decision="APPROVED", action="complete_draft_requirements"))
        self.case.path["gates"] = ["draft", "author_signoff"]
        self.case.save()
        self.claim("start")
        brief = self.call("brief", campaign=False)
        self.assertEqual(brief["decisions"], [fixture.PR])
        self.assertIn(fixture.PR, brief["options"])
        self.assertIsNone(brief["legacy_choice"])
        self.note(fixture.PR)
        self.note(fixture.PR, "--cleanup", "None", "--result", "Author certification pending")
        subprocess.run([*self.next, "defer", fixture.PR, "--evidence", "Pending certification"],
                       cwd=self.state, env=self.env, capture_output=True, check=True)
        self.assertNotIn(fixture.PR, self.call("brief", campaign=False)["options"])
        self.case.row.update(tier="tracked", head="new")
        self.case.save()
        self.assertIn(fixture.PR, self.call("brief", campaign=False)["options"])

    def test_held_or_out_of_scope_never_becomes_an_option(self):
        self.claim("start")
        for tier, repo in [("held", "team/repo"), ("abandoned", "other/repo"), ("tracked", "other/repo")]:
            self.case.row.update(tier=tier, repository=repo)
            self.case.save()
            self.note(fixture.PR, fail=True)

    def test_feedback_can_be_investigated_without_changing_the_maintainer_gate(self):
        self.case.row.update(tier="tracked", ci_action="await_maintainer_review")
        self.case.path["feedback"] = [dict(url=fixture.PR+"#comment", body="What about empty input?")]
        self.case.save()
        self.claim("start")
        brief = self.call("brief", campaign=False)
        self.assertEqual(brief["items"][fixture.PR]["owner"], "maintainer")
        self.note(fixture.PR)
        self.note(fixture.PR, "--cleanup", "None", "--result", "Already answered", "--handled", fixture.PR)
        self.assertNotIn(fixture.PR, self.call("brief", campaign=False)["options"])


class HostStatusTests(unittest.TestCase):
    def test_status_keeps_ownership_separate_from_goal_and_pulse(self):
        import sqlite3
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from delivery.campaign import view

        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(root)))
        control = dict(status="running", owner="fixture")
        self.assertEqual(view(root, control)["host_status"], "unknown")
        path = root / "goals_1.sqlite"
        self.assertFalse(path.exists())
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE thread_goals(thread_id, status)")
        db.execute("INSERT INTO thread_goals VALUES ('fixture', 'usage_limited')")
        db.commit()
        db.close()
        (root / "pace").mkdir()
        write(root / "pace/pace.json", dict(at=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()))
        result = view(root, control)
        self.assertEqual((result["status"], result["host_status"]), ("running", "usage_limited"))
        self.assertGreaterEqual(result["pace_age_seconds"], 3600)
