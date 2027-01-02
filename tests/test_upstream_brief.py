from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from delivery.upstream_brief import build, load, PASS
from delivery.upstream_next import write

PR = "https://github.com/team/repo/pull/3"
IDEA = "proposal:bug"


class BriefTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.now = datetime.now(timezone.utc)
        stamp = self.now.isoformat()
        self.focus = dict(started_at=(self.now - timedelta(days=1)).isoformat(),
                          review_at=(self.now + timedelta(days=1)).isoformat(),
                          repositories=[{"repository": "team/repo"}])
        self.row = dict(url=PR, repository="team/repo", tier="active", state="OPEN",
                        head="a", base="b", ci_action="investigate_failure", checks=[])
        self.path = dict(url=PR, repository="team/repo", head="a", base_tip="b", evidence_current=True,
                         gates=["ci_failed"], feedback=[])
        self.data = {
            "focus": self.focus, "queue": dict(observed_at=stamp, pull_requests=[self.row]),
            "queue-scan-health": dict(at=stamp, board="fresh", phase="complete", exit=0),
            "next-steps": {}, "engagement-holds": [], "next-step-deferrals": {},
            "proposals": {IDEA: dict(id=IDEA, repository="team/repo", state="candidate",
                                     history=[dict(at=stamp, evidence="Reproduce reported failure")])},
            "merge-paths": dict(queue_observed_at=stamp, pull_requests=[self.path]),
            "upstream-events": {},
        }
        (self.state / "authorization.md").write_text("Local only")
        self.save()

    def save(self):
        for key, value in self.data.items():
            write(self.state / (key + ".json"), value)

    def cli(self, *args, fails=False):
        result = subprocess.run([sys.executable, "-B", "-m", "delivery.upstream_next", self.state, *args],
                                capture_output=True, text=True)
        if fails:
            self.assertEqual(result.returncode, 2, result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_compact_view_preserves_pending_head_and_never_serves_as_snapshot(self):
        brief = self.cli("brief")
        brief["last"] = {"choice": PR, "head": "old", "result": None}
        brief["unfinished"] = [{"id": PR, "action": "push"}]
        full = self.state / "full.json"
        write(full, brief)
        cmd = [sys.executable, "-B", "-m", "delivery.upstream_brief", full]
        view = json.loads(subprocess.check_output(cmd))
        for key in ("last", "unfinished", "holds", "authorization", "warnings", "options",
                    "review", "changed", "decisions", "free_bytes", "cutoff"):
            self.assertEqual(view[key], brief[key])
        self.assertEqual(view["items"], {PR: brief["items"][PR]})
        self.assertNotIn("versions", view)
        write(self.state / "display", view)
        self.assertIn("Expected a saved brief", self.cli("note", PR, "--snapshot", self.state / "display",
                      "--reason", "Review", "--wake", "CI", "--dry-run", fails=True))
        detail = json.loads(subprocess.check_output([*cmd, IDEA]))
        self.assertEqual(detail["items"][IDEA], brief["items"][IDEA])
        self.assertEqual(json.loads(full.read_text()), brief)

    def test_wait_ignores_recency_but_wakes_for_portfolio(self):
        from delivery.campaign import signal
        report = self.cli("brief")
        self.assertEqual(signal(report), signal(dict(report, observed_at="later", free_bytes=123)))
        self.assertNotEqual(signal(report), signal(dict(report, portfolio={"version": "new"})))

    def snapshot(self, *args):
        brief = self.cli("brief", *args)
        write(self.state / "seen", brief)
        return brief

    def note(self, choice, *args, fails=False):
        return self.cli("note", choice, "--snapshot", self.state / "seen", "--reason", "Evidence",
                        "--wake", "New feedback", *args, fails=fails)

    def test_review_trace_survives_passes_without_claiming_resolution(self):
        self.row["head"] = "b" * 40
        self.path["head"] = self.row["head"]
        self.save()
        self.snapshot()
        trace = dict(comment=PR + "#discussion_r42", reviewed="a" * 40, fix="b" * 40,
                     cause="Cleared hover too early", test="red.log then green.log",
                     ci="pending", reply=PR + "#discussion_r43", lesson="Check canceled replay")
        path = self.state / "trace.json"
        result = ("--result", "Reproduced and fixed", "--cleanup", "No scratch", "--review-file", path)
        for bad in (dict(fix="c" * 40), dict(comment=PR + "4#discussion_r42"),
                    dict(test=""), dict(status="accepted"), dict(reply="elsewhere")):
            write(path, [trace | bad])
            self.note(PR, *result, fails=True)
        write(path, [trace])
        self.note(PR, "--review-file", path, fails=True)
        self.note("wait", *result, fails=True)
        self.note(PR, *result, "--dry-run")
        self.assertFalse((self.state / PASS).exists())
        self.note(PR, "--result", "Pushed fix", "--cleanup", "None")
        self.snapshot()
        self.note("wait", *result)
        self.assertIn(trace["lesson"], self.snapshot()["review_lessons"])
        self.note("wait", "--result", "CI running", "--cleanup", "None")
        history = self.cli("brief", "--review-history")
        self.assertEqual(history[0]["pr"], PR)
        self.assertEqual(history[0]["comment"], trace["comment"])
        self.assertEqual(history[0]["status"], "pending")
        self.snapshot()
        write(path, [dict(trace, status="approved", evidence=PR + "#pullrequestreview-54")])
        self.note("wait", *result)
        self.assertEqual([r["status"] for r in self.cli("brief", "--review-history")],
                         ["pending", "approved"])

        # A later push must not erase the revision a reviewer resolved.
        self.row["head"] = self.path["head"] = "c" * 40
        self.save()
        self.snapshot()
        decision = dict(trace, status="resolved", evidence=trace["comment"])
        for bad in (trace, dict(decision, fix="d" * 40), dict(decision, cause="Other bug"),
                    dict(decision, reviewed="e" * 40), dict(decision, evidence="elsewhere")):
            write(path, [bad])
            self.note("wait", *result, fails=True)
        write(path, [decision])
        self.note("wait", *result)
        history = self.cli("brief", "--review-history")
        self.assertEqual([(r["status"], r["fix"]) for r in history],
                         [(status, trace["fix"]) for status in ("pending", "approved", "resolved")])
        self.assertEqual(self.snapshot()["items"][PR]["head"], "c" * 40)

    def test_factory_portfolio_report_is_not_a_ranking_config(self):
        write(self.state / "portfolio.json", {"counts": {}, "prs": [], "scorecard": {}})
        self.assertNotIn("portfolio", self.snapshot())
        self.note("intake")
        self.assertEqual(self.snapshot()["last"]["choice"], "intake")

    def test_portfolio_only_adds_advice_without_changing_options(self):
        base = self.snapshot()
        write(self.state / "intake-priorities.json", {"repositories": {"team/repo": dict(
            lane="discovery", reason="Check issues", ratings=dict(reputation=4, ai_infrastructure=3))}})
        write(self.state / "coverage.json", {"team/repo": dict(cursor="2026-01-01T00:00:00Z", next_owner="ADL")})
        current = self.snapshot()
        self.assertEqual(current["options"], base["options"])
        self.assertEqual(current["portfolio"]["research"][0]["score"], 21)
        write(self.state / "coverage.json", {"team/repo": dict(cursor="2026-01-01T00:00:00Z", next_owner="human")})
        self.assertIn("stale", self.note("intake", fails=True))
        self.snapshot()
        self.note("intake")
        self.assertFalse(self.snapshot()["portfolio"]["research"])

    def test_publication_gap_is_visible_until_observer_catches_up(self):
        proposal = self.data["proposals"][IDEA]
        proposal.update(state="published", pr=PR + "9")
        self.save()
        brief = self.snapshot()
        self.assertEqual(brief["awaiting_observation"], [PR + "9"])
        self.assertNotIn(PR + "9", brief["options"])
        proposal["pr"] = PR
        self.save()
        self.assertEqual(self.snapshot()["awaiting_observation"], [])

    def test_experiment_survives_unrelated_pass_and_requires_evidence(self):
        first = self.snapshot()
        result = ("--result", "Base failed too", "--cleanup", "No scratch")
        trial = ("--try-next", "Check base before rebuilding")
        self.note(PR, *trial, fails=True)
        self.note(PR, *result, "--try-next", " ", fails=True)
        self.note(PR, *result, "--verdict", "helped", fails=True)
        self.note(PR, *result, *trial)
        pending = self.snapshot()
        self.assertEqual(pending["experiment"]["change"], trial[1])
        self.assertEqual(pending["options"], first["options"])
        self.note("wait", *result, *trial, fails=True)
        self.note("wait", *result)
        self.assertEqual(self.snapshot()["experiment"], pending["experiment"])
        self.note(IDEA)
        self.snapshot()
        review = ("--result", "Avoided a redundant rebuild", "--cleanup", "No scratch", "--verdict", "helped")
        self.note(IDEA, *review, "--dry-run")
        self.assertEqual(self.cli("brief")["lessons"], [])
        self.note(IDEA, *review)
        self.note(IDEA, *review, fails=True)
        done = self.snapshot()
        self.assertIsNone(done["experiment"])
        self.assertEqual(done["lessons"], [dict(change=trial[1], choice=IDEA, evidence=review[1])])
        self.assertEqual(done["changed"], [])

    def test_drop_replace_and_bound_lessons(self):
        result = ("--result", "Observed outcome", "--cleanup", "No scratch")
        self.snapshot()
        self.note(PR, *result, "--try-next", "First attempt")
        self.snapshot()
        self.note(PR, *result, "--verdict", "drop", "--try-next", "A")
        self.assertEqual(self.snapshot()["lessons"], [])
        for change in "BCDE":
            self.note(PR, *result, "--verdict", "helped", "--try-next", change)
            brief = self.snapshot()
        self.assertEqual([x["change"] for x in brief["lessons"]], ["D", "C", "B"])
        self.assertEqual(brief["experiment"]["change"], "E")

    def test_cli_help_identifies_campaign_effects_without_state(self):
        def help_text(module, *args):
            output = subprocess.check_output([sys.executable, "-B", "-m", module, *args, "--help"], text=True)
            return " ".join(output.split())

        self.assertIn("delivery.upstream_next", help_text("delivery"))
        missing = self.state / "absent"
        overview = help_text("delivery.upstream_next")
        for command, effect in {
            "brief": "Local read", "note": "Local write", "refresh": "Local write",
            "published": "Local lock", "check-issue": "GitHub read", "next": "Local lock",
            "defer": "Local write", "clear": "Local write", "record": "Local write",
        }.items():
            self.assertIn(f"{command} {effect}", overview)
        record = help_text("delivery.upstream_next", missing, "record")
        self.assertIn("GitHub", record)
        self.assertFalse(missing.exists())

    def test_stale_result_preserves_checkpoint_and_cleanup_log(self):
        self.snapshot()
        args = ("--result", "Awaiting review", "--cleanup", "No builds")
        self.note("wait", *args)
        files = [self.state / name for name in (PASS, "cleanup-receipts.log")]
        before = [path.read_bytes() for path in files]
        self.assertIn("Stale", self.note("wait", *args, fails=True))
        self.assertEqual(before, [path.read_bytes() for path in files])

    def test_cleanup_required_before_wait_or_completion(self):
        log = self.state / "cleanup-receipts.log"
        self.snapshot()
        self.assertIn("--cleanup", self.note("wait", "--result", "Waiting", fails=True))
        self.note(IDEA, "--cleanup", "Premature", fails=True)
        self.note(IDEA)
        brief = self.snapshot()
        self.note(IDEA, "--result", "Done", "--cleanup", " ", fails=True)
        args = ("--result", "Done", "--cleanup", "Cleaned 2 MiB")
        self.note(IDEA, *args, "--dry-run")
        self.assertFalse(log.exists())
        self.assertIsNone(self.cli("brief")["last"]["result"])
        self.note(IDEA, *args)
        self.note(IDEA, *args, fails=True)
        receipt = json.loads(log.read_text())
        self.assertEqual(receipt["snapshot_free_bytes"], brief["free_bytes"])
        self.assertGreater(receipt["free_bytes"], 0)
        self.assertEqual(receipt["report"], "Cleaned 2 MiB")
        self.assertEqual(self.snapshot()["last"]["cleanup"]["free_bytes"], receipt["free_bytes"])
        self.note("wait", "--result", "Waiting", "--cleanup", "No scratch")
        self.assertEqual(len(log.read_text().splitlines()), 2)

    def test_read_only_and_multiple_scans(self):
        before = {p: p.read_bytes() for p in self.state.iterdir()}
        first = self.cli("brief")
        self.assertEqual(before, {p: p.read_bytes() for p in self.state.iterdir()})
        self.assertTrue(first["baseline"])
        write(self.state / "first", first)
        self.row["tier"] = "abandoned"
        self.path["feedback"] = [{"url": PR + "#1", "body": "Please add a test"}]
        self.save()
        second = self.snapshot("--since", self.state / "first")
        self.assertNotIn(PR, second["options"])
        self.assertEqual(second["changed"], [PR])
        self.note("wait", "--cleanup", "No builds", "--result", "Awaiting review")
        self.data["merge-paths"]["feedback_delta"] = []
        self.save()
        self.assertEqual(self.snapshot()["changed"], [PR])
        self.path["feedback"][0]["body"] = "Edited"
        self.save()
        self.note("wait", "--cleanup", "No builds", "--result", "Read first version", "--handled", PR)
        self.assertEqual(self.snapshot()["changed"], [PR])
        self.note("wait", "--cleanup", "No builds", "--result", "Read edit", "--handled", PR)
        self.assertEqual(self.cli("brief")["changed"], [])

    def test_comparison_does_not_create_a_lock_or_dispatch(self):
        self.snapshot()
        before = {p: p.read_bytes() for p in self.state.iterdir()}
        decision = self.note(IDEA, "--dry-run")
        self.assertEqual((decision["legacy_choice"], decision["choice"]), (PR, IDEA))
        self.assertEqual(before, {p: p.read_bytes() for p in self.state.iterdir()})
        (self.state / "authorization.md").write_text("Paused")
        self.note(IDEA, fails=True)
        self.assertFalse((self.state / PASS).exists())

    def test_session_choice_survives_restart_and_blocks_duplicate(self):
        first = self.snapshot()
        self.assertEqual(first["legacy_choice"], PR)
        self.assertIn(IDEA, first["options"])
        self.note(IDEA)
        self.assertIn("Stale", self.note(IDEA, fails=True))
        pending = self.snapshot()
        self.assertEqual(pending["last"]["choice"], IDEA)
        self.assertEqual(pending["options"], [])
        self.assertEqual(pending["changed"], [])
        self.assertIn("pending", self.note("wait", "--cleanup", "No builds", "--result", "No", fails=True))
        self.note(IDEA, "--cleanup", "Cleaned 2 MiB", "--result", "tests passed", "--handled", IDEA)
        resumed = self.snapshot()
        self.assertEqual(resumed["last"]["intent"]["choice"], IDEA)
        self.assertNotIn(IDEA, resumed["review"])
        self.assertIn(PR, resumed["review"])
        self.data["proposals"][IDEA]["state"] = "qualified"
        self.save()
        self.assertIn(IDEA, self.cli("brief")["changed"])

    def test_intent_cannot_acknowledge_a_new_revision(self):
        self.snapshot()
        self.note(PR)
        self.row["head"] = self.path["head"] = "b"
        self.save()
        pending = self.snapshot()
        self.assertEqual(pending["last"]["head"], "a")
        self.assertEqual(pending["items"][PR]["head"], "b")
        self.note(PR, "--cleanup", "No builds", "--result", "Inspected a", "--handled", PR, fails=True)
        self.note(PR, "--cleanup", "No builds", "--result", "Inspected a")
        recovered = self.cli("brief")
        self.assertEqual(recovered["last"]["intent"]["head"], "a")
        self.assertEqual(recovered["changed"], [PR])
        self.assertIn(PR, recovered["review"])

    def test_older_intent_leaves_new_feedback_on_same_head_for_review(self):
        self.snapshot()
        self.note(PR)
        checkpoint = json.loads((self.state / PASS).read_text())
        del checkpoint["last"]["head"]  # Saved before intents included a PR head.
        write(self.state / PASS, checkpoint)
        self.path["feedback"] = [{"url": PR + "#2", "body": "Please add a test"}]
        self.save()
        pending = self.snapshot()
        self.assertNotIn("head", pending["last"])
        self.assertEqual(pending["items"][PR]["head"], "a")
        result = ("--result", "Checked original feedback", "--cleanup", "No builds")
        self.assertIn("Evidence changed", self.note(PR, *result, "--handled", PR, fails=True))
        self.note(PR, *result)
        self.assertIn(PR, self.cli("brief")["review"])

    def test_invalidation_and_holds(self):
        self.snapshot()
        self.row["head"] = "new"
        self.save()
        self.note(PR, fails=True)
        self.assertFalse((self.state / PASS).exists())
        self.data["engagement-holds"] = [dict(organization="TEAM", state="do_not_engage")]
        self.save()
        self.assertEqual(self.snapshot()["options"], ["intake"])
        self.note(IDEA, fails=True)
        self.note("intake", "--cleanup", "No builds", "--result", "No qualified issue")
        self.assertEqual(self.cli("brief")["options"], [])

    def test_offline_timestamp_changes_and_checks(self):
        with patch("subprocess.run", side_effect=AssertionError), patch("socket.socket", side_effect=AssertionError):
            data = load(self.state)
            first = build(data, self.now)
            later = self.now + timedelta(minutes=30)
            data["queue"]["observed_at"] = data["queue-scan-health"]["at"] = later.isoformat()
            data["merge-paths"]["queue_observed_at"] = later.isoformat()
            self.assertEqual(build(data, later, first)["changed"], [])
            data["queue"]["pull_requests"][0]["checks"] = [{"name": "CI", "state": "failed"}]
            self.assertEqual(build(data, later, first)["changed"], [PR])
            data["queue"]["pull_requests"][0]["checks"] = []
            data["queue"]["pull_requests"][0]["base"] = "other"
            self.assertEqual(build(data, later, first)["changed"], [PR])

    def test_scan_cache_is_context_only(self):
        data = load(self.state)
        before = build(data, self.now)
        self.assertIsNone(before["scan_cached_merges"])
        for count in (0, 1):
            data["queue-scan-health"]["cached_merges"] = count
            after = build(data, self.now)
            self.assertEqual(after, dict(before, scan_cached_merges=count))
        data["queue-scan-health"]["exit"] = 1
        self.assertIsNone(build(data, self.now)["scan_cached_merges"])

    def test_stale_partial_missing_reports_and_cutoff(self):
        data = load(self.state)
        for report in (None, {"queue_observed_at": "older"}, dict(data["merge-paths"], errors=["failed"])):
            data["merge-paths"] = report
            brief = build(data, self.now)
            self.assertTrue(brief["warnings"])
            self.assertNotIn("gates", brief["items"][PR])
        data = load(self.state)
        data["queue-scan-health"]["at"] = self.focus["started_at"]
        self.assertFalse(build(data, self.now)["options"])
        for hours in (2, 25):
            self.assertFalse(build(load(self.state), self.now + timedelta(hours=hours))["options"])

    def test_prior_day_intake_cannot_acknowledge_today(self):
        self.snapshot()
        self.note("intake")
        checkpoint = json.loads((self.state / PASS).read_text())
        checkpoint["last"]["day"] = "intake:2000-01-01"
        write(self.state / PASS, checkpoint)
        self.snapshot()
        self.note("intake", "--cleanup", "No builds", "--result", "Prior day complete")
        self.assertIn("intake", self.cli("brief")["options"])

    def test_pending_outreach_blocks_choices_until_confirmed(self):
        receipt = {"state": "pending_confirmation", "batch": {"pull_requests": [PR]}}
        path = self.state / "outreach-receipts.json"
        write(path, [receipt])
        brief = build(load(self.state), self.now)
        self.assertEqual(brief["unfinished"], [{"id": PR, "action": "outreach"}])
        self.assertFalse(brief["options"])
        write(path, [{**receipt, "state": "posted"}])
        self.assertIn(PR, build(load(self.state), self.now)["options"])

    def test_deferral_interruption_and_partial_scan(self):
        data = load(self.state)
        data["next-step-deferrals"][PR] = dict(head="a", signal="investigate_failure", evidence="External")
        self.assertNotIn(PR, build(data, self.now)["options"])
        data["receipts"] = {"x": {"decision": {"id": PR, "action": "publish"}}}
        data["upstream-events"] = {"event": {"interruption": {"reason": "timeout"}}}
        brief = build(data, self.now)
        self.assertEqual(len(brief["unfinished"]), 2)
        self.assertFalse(brief["options"])
