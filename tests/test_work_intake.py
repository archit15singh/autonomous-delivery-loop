import subprocess
import unittest
from unittest.mock import patch

from delivery.work_intake import intake, issue_coverage


ISSUE = "https://github.com/example/repo/issues/42"
PR = "https://github.com/example/repo/pull/43"


def response(*, state="OPEN", reason=None, linked=(), refs=(), after=None, more_links=False):
    return {"data": {"repository": {"issue": {
        "state": state,
        "stateReason": reason,
        "closedByPullRequestsReferences": {
            "nodes": list(linked), "pageInfo": {"hasNextPage": more_links},
        },
        "timelineItems": {
            "nodes": [{"source": pr} for pr in refs],
            "pageInfo": {"hasNextPage": after is not None, "endCursor": after},
        },
    }}}}


def reference(state, repo="example/repo"):
    return {"state": state, "url": PR, "repository": {"nameWithOwner": repo}}


class IssueCoverageTests(unittest.TestCase):
    @patch("delivery.work_intake.gh_json")
    def test_closed_attempts_are_visible_without_disqualifying_an_open_issue(self, github):
        other = PR.replace("/43", "/44")
        github.side_effect = [
            response(linked=[{"url": other, "state": "CLOSED"}], after="next"),
            response(refs=[reference("CLOSED"), {**reference("CLOSED"), "url": other},
                           {**reference("CLOSED", "other/repo"), "url": "https://github.com/other/repo/pull/1"}]),
        ]
        self.assertEqual(issue_coverage(ISSUE), {
            "route": "eligible", "reason": "no_recorded_fix", "closed_unmerged_prs": [PR, other],
        })

    @patch("delivery.work_intake.gh_json")
    def test_open_cross_reference_found_on_later_page(self, github):
        github.side_effect = [
            response(refs=[reference("OPEN", "other/repo"), {}], after="next"),
            response(refs=[reference("OPEN")]),
        ]
        self.assertEqual(issue_coverage(ISSUE), {
            "route": "skip", "reason": "existing_open_pr", "related_prs": [PR],
        })
        self.assertIn("after=next", github.call_args.args)

    @patch("delivery.work_intake.gh_json")
    def test_resolved_issue_and_linked_merge_skip_but_informal_merge_needs_review(self, github):
        github.side_effect = [
            response(state="CLOSED", reason="COMPLETED"),
            response(linked=[{"url": PR, "state": "MERGED"}]),
            response(refs=[reference("MERGED")]),
            response(refs=[reference("CLOSED")]),
        ]
        self.assertEqual(issue_coverage(ISSUE)["reason"], "already_solved")
        self.assertEqual(issue_coverage(ISSUE)["related_prs"], [PR])
        self.assertEqual(issue_coverage(ISSUE)["reason"], "merged_reference_needs_review")
        self.assertEqual(issue_coverage(ISSUE)["route"], "eligible")
        self.assertEqual(intake({"state": "OPEN", "solved": True})["route"], "skip")

    @patch("delivery.work_intake.gh_json")
    def test_unavailable_or_incomplete_lookup_does_not_clear_issue(self, github):
        github.side_effect = [
            response(more_links=True),
            subprocess.CalledProcessError(1, ["gh"]),
            response(after="repeated"),
            response(after="repeated"),
        ]
        for _ in range(3):
            self.assertEqual(issue_coverage(ISSUE), {
                "route": "wait", "reason": "issue_coverage_incomplete",
            })

    @patch("delivery.work_intake.gh_json")
    def test_reviewed_merged_reference_only_clears_that_ambiguous_pr(self, github):
        other = {**reference("MERGED"), "url": "https://github.com/example/repo/pull/44"}
        github.side_effect = [
            response(refs=[reference("MERGED")]),
            response(refs=[reference("MERGED"), other]),
            response(refs=[reference("MERGED"), {**other, "state": "OPEN"}]),
            response(linked=[{"url": PR, "state": "MERGED"}]),
            response(refs=[reference("MERGED")], more_links=True),
            response(),
        ]
        for route, reason in (
            ("eligible", "no_recorded_fix"),
            ("wait", "merged_reference_needs_review"),
            ("skip", "existing_open_pr"),
            ("skip", "already_solved"),
            ("wait", "issue_coverage_incomplete"),
            ("wait", "reviewed_reference_not_found"),
        ):
            with self.subTest(reason=reason):
                result = issue_coverage(ISSUE, reviewed_non_fixes=[PR])
                self.assertEqual((result["route"], result["reason"]), (route, reason))
