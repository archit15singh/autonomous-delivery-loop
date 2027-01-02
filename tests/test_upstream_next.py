from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from delivery.upstream_holds import STANDING_PR_HOLD
from delivery.upstream_next import main, write, project, read, record, select_next


class NextStepTests(unittest.TestCase):
    @patch("delivery.upstream_next.issue_coverage")
    @patch("delivery.campaign.mutation")
    def test_managed_candidate_and_scope_review(self, mutation, coverage):
        state = Path(self.enterContext(TemporaryDirectory()))
        write(state / "campaign.json", {})
        args = Namespace(id="proposal:example", status="candidate", repository="example/repo",
                         issue="https://github.com/example/repo/issues/42", evidence="source", pr=None)
        coverage.return_value = dict(route="skip", reason="existing_open_pr")
        with self.assertRaisesRegex(ValueError, "existing_open_pr"):
            record(state, args, "now")
        self.assertFalse((state / "proposals.json").exists())
        coverage.return_value = dict(route="eligible")
        record(state, args, "now")
        args.issue = args.repository = None
        for args.status in ("qualified", "implementation"):
            record(state, args, "now")
        args.status = "verification"
        with self.assertRaisesRegex(ValueError, "scope-review"):
            record(state, args, "now")
        args.scope_review = "Only the parser and its failing control"
        record(state, args, "now")
        item = read(state / "proposals.json", {})[args.id]
        self.assertEqual(item["history"][-1]["scope_review"], args.scope_review)

    def test_standing_hold_survives_a_queue_without_hold_metadata(self):
        with TemporaryDirectory() as root:
            write(Path(root) / "queue.json", {"pull_requests": [{
                "url": STANDING_PR_HOLD, "repository": "nektos/act", "tier": "active",
                "state": "OPEN", "head": "a" * 40, "ci_action": "investigate_failure",
            }]})
            with patch("sys.argv", ["next", root, "next"]), patch("builtins.print") as output:
                main()
            output.assert_called_once_with("null")

    def test_failed_write_keeps_previous_snapshot_and_removes_scratch(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "queue.json"
            write(path, {"old": True})
            with self.assertRaises(TypeError):
                write(path, {"invalid": set()})
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(read(path, {}), {"old": True})

    @patch("delivery.upstream_next.issue_coverage")
    def test_issue_proposal_does_not_qualify_with_an_existing_pr(self, coverage):
        issue = "https://github.com/example/repo/issues/42"
        competing = "https://github.com/example/repo/pull/43"
        coverage.return_value = {"route": "skip", "reason": "existing_open_pr", "related_prs": [competing]}
        args = Namespace(id="proposal:example:42", status="candidate", repository="example/repo",
                         issue=issue, evidence="Issue report", pr=None)
        with TemporaryDirectory() as root:
            state = Path(root)
            record(state, args, "first")
            with self.assertRaisesRegex(ValueError, "already has a proposal"):
                record(state, Namespace(**{**vars(args), "id": "proposal:second"}), "second")
            with self.assertRaisesRegex(ValueError, competing):
                record(state, Namespace(**{**vars(args), "status": "qualified", "repository": None,
                                          "issue": None}), "third")
            saved = read(state / "proposals.json", {})[args.id]
            self.assertEqual((saved["state"], saved["issue"]), ("candidate", issue))
        coverage.assert_called_once_with(issue, reviewed_non_fixes=[])

    @patch("delivery.upstream_next.issue_coverage")
    def test_issue_proposal_rechecks_its_reviewed_reference_on_transition(self, coverage):
        issue = "https://github.com/example/repo/issues/42"
        rollback = "https://github.com/example/repo/pull/43"
        coverage.side_effect = [
            {"route": "eligible", "reason": "no_recorded_fix"},
            {"route": "skip", "reason": "existing_open_pr"},
        ]
        args = dict(id="proposal:example:42", status="candidate", repository="example/repo",
                    issue=issue, evidence="Issue report", pr=None)
        with TemporaryDirectory() as root:
            state = Path(root)
            record(state, Namespace(**args), "first")
            args.update(status="qualified", issue=None, repository=None, reviewed_reference=[rollback],
                        evidence="The merged PR reverted the broken upgrade. Main still uses the old version.")
            record(state, Namespace(**args), "second")
            args.update(status="implementation", reviewed_reference=[])
            with self.assertRaisesRegex(ValueError, "existing_open_pr"):
                record(state, Namespace(**args), "third")
            saved = read(state / "proposals.json", {})[args["id"]]
        self.assertEqual(saved["reviewed_non_fixes"], [rollback])
        self.assertEqual(saved["state"], "qualified")
        self.assertEqual(coverage.call_count, 2)
        coverage.assert_called_with(issue, reviewed_non_fixes=[rollback])

    @patch("delivery.work_intake.gh_json")
    def test_tracking_issue_followup_needs_verified_partial_merge(self, github):
        from tests.test_work_intake import ISSUE, PR, reference, response
        args = dict(id="proposal:second", status="candidate", repository="example/repo",
                    issue=ISSUE, evidence="Separate operator still retains values", pr=None)
        with TemporaryDirectory() as root:
            state = Path(root)
            path = state / "proposals.json"
            path.write_text(json.dumps({"proposal:first": {
                "issue": ISSUE, "state": "published", "pr": PR}}))
            with self.assertRaisesRegex(ValueError, "already has a proposal"):
                record(state, Namespace(**args), "first")
            args["reviewed_reference"] = [PR]
            for blocked in (response(), response(refs=[reference("OPEN")]),
                            response(linked=[{"url": PR, "state": "MERGED"}]),
                            response(refs=[reference("MERGED")], more_links=True)):
                github.return_value = blocked
                with self.assertRaisesRegex(ValueError, "coverage blocks"):
                    record(state, Namespace(**args), "blocked")
                self.assertNotIn(args["id"], read(path, {}))
            github.return_value = response(refs=[reference("MERGED")])
            record(state, Namespace(**args), "verified")
            saved = read(path, {})
            self.assertEqual(saved["proposal:first"]["pr"], PR)
            self.assertEqual(saved[args["id"]]["reviewed_non_fixes"], [PR])
            args["id"] = "proposal:third"
            with self.assertRaisesRegex(ValueError, "already has a proposal"):
                record(state, Namespace(**args), "duplicate")

    def test_deferred_proposal_yields_until_its_next_transition(self):
        board = {"pull_requests": [], "focus": {"repositories": [{"repository": "example/repo"}]}}
        proposals = {
            "blocked": {"id": "blocked", "repository": "example/repo", "state": "implementation",
                        "history": [{"at": "first"}]},
            "next": {"id": "next", "repository": "example/repo", "state": "candidate"},
        }
        deferred = {"blocked": {"proposal_state": "implementation", "transition_at": "first",
                                "evidence": "Waiting for build capacity"}}
        report = project(board, proposals, {}, "now", deferrals=deferred)
        self.assertEqual(select_next(report)["id"], "next")
        proposals["blocked"]["history"].append({"at": "second"})
        report = project(board, proposals, report, "later", deferrals=deferred)
        self.assertEqual(select_next(report)["id"], "blocked")

    def test_deferral_clears_on_new_head_and_holds_park_proposal(self):
        url = "https://github.com/example/repo/pull/1"
        row = {"url": url, "repository": "example/repo", "tier": "active",
               "head": "first", "ci_action": "check_branch_update"}
        board = {"pull_requests": [row], "focus": {"repositories": [{"repository": "example/repo"}]}}
        proposal = {"id": "proposal:one", "repository": "example/repo", "state": "candidate"}
        proposals = {proposal["id"]: proposal}
        deferred = {url: {"head": "first", "signal": "check_branch_update", "evidence": "Waiting for space"}}
        report = project(board, proposals, {}, "now", {"example"}, deferred)
        self.assertFalse(any(item["runnable"] for item in report["items"]))
        row["head"] = "second"
        report = project(board, proposals, report, "later", {"example"}, deferred)
        self.assertEqual(report["items"][0]["id"], url)
        self.assertFalse(report["items"][0]["runnable"])
        report = project(board, proposals, report, "later", deferrals=deferred)
        self.assertTrue(report["items"][0]["runnable"])

    def test_next_prefers_existing_work_then_in_flight_proposals(self):
        url = "https://github.com/example/repo/pull/1"
        row = {"url": url, "repository": "example/repo", "tier": "active",
               "head": "first", "ci_action": "check_branch_update"}
        board = {"pull_requests": [row], "focus": {"repositories": [{"repository": "example/repo"}]}}
        proposals = {
            state: {"id": state, "repository": "example/repo", "state": state}
            for state in ("candidate", "implementation", "ready")
        }
        report = project(board, proposals, {}, "now")
        self.assertEqual(select_next(report, allow_publish=True)["id"], url)
        row["ci_action"] = "await_approval"
        report = project(board, proposals, {}, "later")
        self.assertEqual(select_next(report)["id"], "implementation")
        self.assertEqual(select_next(report, allow_publish=True)["id"], "ready")
        self.assertIsNone(select_next(project(board, proposals, {}, "later", {"example"}), allow_publish=True))
