import unittest
from unittest.mock import patch

from delivery.upstream_handoff import inspect, inspect_published


class HandoffTest(unittest.TestCase):
    issue = "https://github.com/example/project/issues/7"
    pr = "https://github.com/example/project/pull/8"
    proposal = {
        "id": "proposal:example:7", "repository": "example/project",
        "state": "published", "issue": issue, "pr": pr,
    }

    def setUp(self):
        self.requests = self.enterContext(patch("delivery.github.gh_json", return_value={"users": [], "teams": []}))

    @patch("delivery.upstream_handoff.gh_json")
    def test_team_missing_from_pr_summary_is_still_reported(self, github):
        self.requests.return_value = {"users": [], "teams": [{"slug": "bandit"}]}
        github.side_effect = [{"login": "contributor"}, self.pull_request(),
                              [[self.comment("contributor", self.pr, "note")]]]
        result = inspect(self.proposal)
        self.assertEqual(result["review_requests"], [{"slug": "bandit"}])
        self.assertIn("existing review request", result["next"])

    @patch("delivery.upstream_handoff.issue_coverage")
    def test_ready_publication_handoff_uses_live_issue_coverage(self, coverage):
        coverage.return_value = {"route": "eligible"}
        result = inspect({**self.proposal, "state": "ready"})
        self.assertIn("under supervision", result["next"])
        coverage.assert_called_once_with(self.issue, reviewed_non_fixes=[])

    @patch("delivery.upstream_handoff.issue_coverage")
    def test_new_competing_pr_changes_the_ready_handoff(self, coverage):
        coverage.return_value = {"route": "skip", "related_prs": [self.pr]}
        result = inspect({**self.proposal, "state": "ready"})
        self.assertEqual(result["coverage"]["related_prs"], [self.pr])
        self.assertIn("Resolve live issue coverage", result["next"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_exact_owned_pr_and_issue_comment_keep_draft_out_of_review(self, github):
        github.side_effect = [
            {"login": "contributor"},
            self.pull_request(isDraft=True, closingIssuesReferences=[{"url": self.issue}]),
            [
                [self.comment("contributor", self.pr + "0", "wrong-pr"),
                 self.comment("maintainer", self.pr, "different-author")],
                [self.comment("contributor", f"Opened [{self.pr}]({self.pr}).", "verified-note")],
            ],
        ]
        result = inspect(self.proposal)
        self.assertTrue(result["closing_link"])
        self.assertEqual(result["head"], "head")
        self.assertEqual(result["issue_notes"], ["verified-note"])
        self.assertIn("draft requirements", result["next"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_body_reference_does_not_claim_a_live_closing_link(self, github):
        github.side_effect = [{"login": "contributor"}, self.pull_request(), [[]]]
        result = inspect(self.proposal)
        self.assertFalse(result["closing_link"])
        self.assertTrue(result["closing_reference_in_body"])
        self.assertIn("one issue update", result["next"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_nonclosing_references_leave_the_issue_open(self, github):
        for body in ("Part of #7. DOM order stays open.", "For #7, a rotated square could drift."):
            with self.subTest(body=body):
                github.side_effect = [{"login": "contributor"}, self.pull_request(body=body), [[]]]
                result = inspect(self.proposal)
                self.assertTrue(result["related_reference_in_body"])
                self.assertFalse(result["closing_reference_in_body"])
                self.assertFalse(result["closing_link"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_partial_fix_reference_and_shorthand_issue_note(self, github):
        github.side_effect = [
            {"login": "contributor"}, self.pull_request(body="Refs #7."),
            [[self.comment("contributor", "PR #8 documents a workaround.", "note")]],
        ]
        result = inspect(self.proposal)
        self.assertTrue(result["related_reference_in_body"])
        self.assertFalse(result["closing_reference_in_body"])
        self.assertEqual(result["issue_notes"], ["note"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_issue_note_accepts_github_references_for_this_repository_only(self, github):
        github.side_effect = [
            {"login": "contributor"}, self.pull_request(body="Fixes example/project#7"),
            [[self.comment("contributor", "The fix is in #8.", "short"),
              self.comment("contributor", "See Example/Project#8 for the fix.", "qualified"),
              self.comment("contributor", "Compare other/project#8.", "other-repo"),
              self.comment("contributor", "Compare unrelated-example/project#8.", "similar-repo"),
              self.comment("contributor", "The follow-up is #80.", "other-number")]],
        ]
        result = inspect(self.proposal)
        self.assertEqual(result["issue_notes"], ["short", "qualified"])
        self.assertTrue(result["closing_reference_in_body"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_wrong_pr_author_prevents_outreach(self, github):
        github.side_effect = [{"login": "contributor"}, self.pull_request(author={"login": "someone-else"})]
        with self.assertRaisesRegex(ValueError, "authenticated contributor"):
            inspect(self.proposal)
        self.assertEqual(github.call_count, 2)

    @patch("delivery.upstream_handoff.gh_json")
    def test_existing_review_request_becomes_monitoring_work(self, github):
        github.side_effect = [
            {"login": "contributor"},
            self.pull_request(reviewRequests=[{"login": "reviewer"}]),
            [[self.comment("contributor", self.pr, "note")]],
        ]
        self.assertIn("existing review request", inspect(self.proposal)["next"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_review_decision_prioritizes_requested_changes(self, github):
        github.side_effect = [
            {"login": "contributor"}, self.pull_request(reviewDecision="CHANGES_REQUESTED"), [[]],
        ]
        result = inspect(self.proposal)
        self.assertEqual(result["review_decision"], "CHANGES_REQUESTED")
        self.assertIn("requested changes", result["next"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_approval_with_issue_note_recommends_monitoring(self, github):
        github.side_effect = [
            {"login": "contributor"}, self.pull_request(reviewDecision="APPROVED"),
            [[self.comment("contributor", self.pr, "verified-note")]],
        ]
        self.assertIn("Monitor the approved PR", inspect(self.proposal)["next"])

    @patch("delivery.upstream_handoff.gh_json")
    def test_batch_retains_successful_reads_and_marks_failures(self, github):
        github.side_effect = [
            {"login": "contributor"}, self.pull_request(), [[]], OSError("GitHub unavailable"),
        ]
        other = {**self.proposal, "id": "proposal:other", "pr": self.pr + "9"}
        report = inspect_published([
            self.proposal, {**self.proposal, "state": "ready"}, {**self.proposal, "issue": ""}, other,
        ])
        self.assertEqual([row["pr"] for row in report["items"]], [self.pr])
        self.assertEqual(report["errors"], [{"proposal": other["id"], "issue": self.issue,
                                            "pr": other["pr"], "error": "GitHub unavailable"}])
        self.assertEqual(github.call_count, 4)

    def pull_request(self, **updates):
        return {
            "url": self.pr, "state": "OPEN", "isDraft": False, "headRefOid": "head",
            "author": {"login": "contributor"}, "body": "## Issues\n\n- Fixes #7",
            "closingIssuesReferences": [], "reviewDecision": "", "reviewRequests": [], **updates,
        }

    @staticmethod
    def comment(login, body, url):
        return {"user": {"login": login}, "body": body, "html_url": url}
