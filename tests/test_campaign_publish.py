from argparse import Namespace
import os
import unittest
from unittest.mock import patch

from delivery import campaign, campaign_publish as publish
from delivery.upstream_loop import plan
from delivery.upstream_next import project, read, write
from delivery.upstream_receipts import RECEIPT_FILE
from tests import test_upstream_brief as fixtures


class CampaignPublishTests(unittest.TestCase):
    def setUp(self):
        f = fixtures.BriefTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.state = f.state
        f.focus["author"] = "me"
        f.row.update(head="a"*40, base="b"*40, ci_action="resolve_conflicts")
        f.path.update(head=f.row["head"], base_tip=f.row["base"])
        f.save()
        (self.state / "authorization.md").write_text("Approved fork updates")
        f.snapshot()
        f.note(fixtures.PR)
        self.enterContext(patch.object(campaign, "POINTER", self.state / "pointer"))
        campaign.bind(self.state)
        _, claim = campaign.transition(self.state, Namespace(command="start", owner="test"))
        self.enterContext(patch.dict(os.environ, ADL_RUN_ID=claim["run_id"]))
        job = dict(adapter="github_branch", head_repository="me/repo", branch="fix",
                   base=f.row["base"], base_branch="main", cwd=str(self.state))
        policy = dict(authorized_writes=["publish"], jobs={fixtures.PR:dict(
            verify={}, repair={}, verify_candidate={}, publish=job)})
        write(self.state / "autonomous-loop-policy.json", policy)
        report = project(f.data["queue"], {}, {}, f.now.isoformat())
        history = {}
        for result in [dict(outcome="reproduced"), dict(outcome="candidate", candidate="c"*40),
                       dict(outcome="verified", head=f.row["head"], candidate="c"*40, base=f.row["base"])]:
            decision = plan(self.state, policy, report, history)[0]
            history[decision["key"]] = dict(decision=decision, result=result)
        write(self.state / RECEIPT_FILE, history)
        self.key = publish.preview(self.state)[0]
        self.enterContext(patch.object(publish, "inspect"))
        self.enterContext(patch.object(publish, "gh_json", side_effect=[
            {"login": "me"}, {"author": {"login": "me"}}, {"permissions": {"push": True}}]))

    @patch("delivery.upstream_loop.inspect_commits", return_value=("c"*40, 1, []))
    def test_lost_response_never_repeats_push(self, check):
        with patch("delivery.upstream_loop.gh_json", side_effect=[
            {"sha": "b"*40}, {"state":"open", "draft":False, "head":{
                "sha":"a"*40, "repo":{"full_name":"me/repo"}, "ref":"fix"}, "base":{"ref":"main"}},
            TimeoutError("response lost")
        ]), patch("subprocess.check_output", return_value="a"*40), patch("subprocess.run") as run:
            with self.assertRaises(TimeoutError):
                publish.apply(self.state, self.key)
            with self.assertRaises(ValueError):
                publish.apply(self.state, self.key)
            check.assert_called_once_with(str(self.state), "b"*40, candidate="c"*40)
            self.assertEqual(sum(call.args[0][:2] == ["git", "push"] for call in run.call_args_list), 1)
        history = read(self.state / RECEIPT_FILE, {})
        self.assertEqual(sum("result" not in r for r in history.values()), 1)
        with patch.object(publish, "gh_json", side_effect=[{"headRefOid": "a"*40}, {"headRefOid": "c"*40}]):
            with self.assertRaisesRegex(ValueError, "not confirmed"):
                publish.reconcile(self.state, fixtures.PR)
            pending = next(r for r in history.values() if "result" not in r)
            pending["result"] = {"outcome": "uncertain"}
            write(self.state / RECEIPT_FILE, history)
            self.assertEqual(publish.reconcile(self.state, fixtures.PR)["outcome"], "published")
        self.assertTrue(all("result" in row for row in read(self.state / RECEIPT_FILE, {}).values()))

    def test_mismatched_proof_rejects_preview(self):
        history = read(self.state / RECEIPT_FILE, {})
        for entry in history.values():
            if entry["decision"]["action"] == "verify_candidate":
                entry["result"]["candidate"] = "d"*40
        write(self.state / RECEIPT_FILE, history)
        with self.assertRaisesRegex(ValueError, "verified base"):
            publish.preview(self.state)

    def test_pause_before_write_prevents_reservation(self):
        def race(action, *, before_write):
            campaign.transition(self.state, Namespace(command="pause"))
            before_write()
            self.fail("pause lost")
        with patch.object(publish, "publish_branch", race), self.assertRaisesRegex(ValueError, "ownership"):
            publish.apply(self.state, self.key)
        self.assertEqual(len(read(self.state / RECEIPT_FILE, {})), 3)

    def test_hold_after_preview_prevents_publication(self):
        write(self.state / "engagement-holds.json", [dict(organization="TEAM", state="do_not_engage")])
        with self.assertRaises(ValueError):
            publish.apply(self.state, self.key)
        publish.inspect.assert_not_called()

    def test_personal_gate_stops_otherwise_verified_update(self):
        path = self.state / "merge-paths.json"
        report = read(path, {})
        report["pull_requests"][0]["gates"] = ["author_signoff"]
        write(path, report)
        from delivery.upstream_brief import PASS, build, load
        from datetime import datetime, timezone
        checkpoint = read(self.state / PASS, {})
        checkpoint["last"]["version"] = build(load(self.state), datetime.now(timezone.utc))["versions"][fixtures.PR]
        write(self.state / PASS, checkpoint)
        with self.assertRaisesRegex(ValueError, "uninterrupted evidence"):
            publish.preview(self.state)

    def test_changed_policy_before_branch_update(self):
        rules = {"pr_description": "human_required"}
        note = dict(source="https://example.org/rules", checked_at="2027-01-01", requirements=rules)
        coverage = {"TEAM/repo": dict(contribution_policy=note)}
        write(self.state / "coverage.json", coverage)
        self.assertEqual(publish.preview(self.state)[0], self.key)
        rules["code"] = "prohibited"
        write(self.state / "coverage.json", coverage)
        with self.assertRaisesRegex(ValueError, "No authorized publication"):
            publish.preview(self.state)
