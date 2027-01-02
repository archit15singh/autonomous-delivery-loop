from datetime import datetime, timezone
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from delivery import upstream_merge_paths as paths
from delivery.upstream_next import write


URL = "https://github.com/example/repo/pull/1"
HEAD = "a" * 40
BASE = "b" * 40
BASE_TIP = "c" * 40
STAMP = "2026-12-15T16:00:00Z"


class MergePathTests(unittest.TestCase):
    def test_pr_base_and_branch_tip_are_distinct_and_an_edited_pr_is_stale(self):
        review = {"action": "await_maintainer_review", "decision": "REVIEW_REQUIRED", "base_tip": BASE_TIP}
        row = {"head": HEAD, "base": BASE_TIP, "updated_at": STAMP, "review": review,
               "tier": "active", "ci_action": "checks_passed"}
        observed = {**row, "base": BASE, "draft": False, "action": "checks_passed"}
        pr = {"title": "Fix issue", "state": "open", "head": {"sha": HEAD}, "base": {"sha": BASE},
              "updated_at": STAMP, "draft": False, "user": {"login": "author"}}
        step = {"owner": "maintainer", "next": "Monitor for review."}
        with patch.object(paths, "received_feedback", return_value=[]), patch.object(paths, "gh_json", return_value=pr):
            current = paths.inspect(URL, row, observed, step, "author", False)
            pr["head"]["sha"] = "d" * 40
            stale = paths.inspect(URL, row, observed, step, "author", False)
        self.assertTrue(current["evidence_current"])
        self.assertEqual((current["base"], current["base_tip"]), (BASE, BASE_TIP))
        self.assertEqual(current["gates"], ["maintainer_review"])
        self.assertEqual(stale["gates"], ["refresh_evidence"])
        self.assertFalse(stale["contributor_runnable"])

    def test_feedback_includes_external_and_bot_comments_and_empty_approvals(self):
        common = {"author_association": "NONE", "updated_at": STAMP}
        def item(fragment, login, **fields):
            return {**common, "html_url": URL + "#" + fragment, "user": {"login": login}, **fields}
        discussion = [
            item("self", "Author", body="Our reply"),
            item("comment", "reviewer", body="Please rebase"),
            item("bot", "ci[bot]", body="Status update"),
            item("inline", "owner", created_at="2026-12-14T16:00:00Z", body="Try this", pull_request_review_id=1, commit_id=HEAD),
            item("approval", "owner", state="APPROVED", author_association="MEMBER", commit_id=HEAD),
            item("pending", "owner", state="PENDING", body="Unsubmitted"),
        ]
        with patch.object(paths, "pr_discussion", return_value=discussion):
            feedback = {item["url"].split("#")[1]: item for item in paths.received_feedback("example/repo", 1, "author")}
        self.assertEqual(set(feedback), {"comment", "bot", "inline", "approval"})
        self.assertEqual(feedback["bot"]["participant"], "bot")
        self.assertEqual(feedback["approval"]["participant"], "maintainer")
        self.assertEqual(feedback["inline"]["head"], HEAD)
        self.assertEqual(feedback["inline"]["sent_at"], "2026-12-14T16:00:00Z")
        self.assertEqual(feedback["inline"]["at"], STAMP)

    def test_merge_distance_keeps_held_work_below_eligible_review_and_merges(self):
        pending = {"url": URL, "repository": "example/repo", "tier": "backburner", "held": False,
                   "evidence_current": True, "checks_passed": True, "gates": ["maintainer_review"],
                   "contributor_runnable": False}
        merge = {**pending, "url": URL + "0", "gates": ["maintainer_merge"]}
        held = {**merge, "url": URL + "1", "held": True}
        small = {**pending, "url": URL + "2", "size": {"files": 1, "additions": 2, "deletions": 1}}
        large = {**pending, "url": URL + "3", "size": {"files": 3, "additions": 30, "deletions": 10}}
        self.assertEqual(sorted([held, pending, merge, large, small], key=lambda row: paths.rank_key(row, {})),
                         [merge, small, large, pending, held])

    def test_new_feedback_is_detected_once_and_survives_a_partial_lookup(self):
        now = datetime(2026, 12, 15, 17, tzinfo=timezone.utc)
        focus = {"author": "author", "repositories": [{"repository": "example/repo"}],
                 "started_at": "2026-12-12T00:00:00Z", "review_at": "2026-12-19T00:00:00Z"}
        received = {"url": URL + "#review", "at": STAMP, "body": "Please sign off"}
        row = {"url": URL, "repository": "example/repo", "tier": "backburner", "held": False,
               "evidence_current": True, "checks_passed": True, "gates": ["maintainer_review"],
               "contributor_runnable": False, "feedback": [received]}
        with TemporaryDirectory() as directory:
            state = Path(directory)
            with patch.object(paths, "search", return_value=[{"html_url": URL}]), \
                    patch.object(paths, "inspect", side_effect=[row, ValueError("unavailable"), row]):
                first = paths.build_report(state, focus, now)
                write(state / "merge-paths.json", first)
                partial = paths.build_report(state, focus, now)
                write(state / "merge-paths.json", partial)
                recovered = paths.build_report(state, focus, now)
        self.assertEqual(len(first["feedback_delta"]), 1)
        self.assertEqual(len(partial["errors"]), 1)
        self.assertEqual(recovered["feedback_delta"], [])
        self.assertEqual(recovered["recent_feedback"], first["feedback_delta"])

    def test_transient_command_error_retries_one_pr_without_losing_coverage(self):
        now = datetime(2026, 12, 15, 17, tzinfo=timezone.utc)
        focus = {"author": "author", "repositories": [{"repository": "example/repo"}],
                 "started_at": "2026-12-12T00:00:00Z", "review_at": "2026-12-19T00:00:00Z"}
        row = {"url": URL, "repository": "example/repo", "tier": "active", "held": False,
               "evidence_current": True, "checks_passed": True, "gates": ["maintainer_review"],
               "contributor_runnable": False, "feedback": []}
        with TemporaryDirectory() as directory:
            with patch.object(paths, "search", return_value=[{"html_url": URL}]), \
                    patch.object(paths, "sleep") as wait, \
                    patch.object(paths, "inspect", side_effect=[CalledProcessError(1, "gh"), row]) as inspect:
                report = paths.build_report(Path(directory), focus, now)
        self.assertEqual(inspect.call_count, 2)
        wait.assert_called_once_with(2)
        self.assertEqual((report["errors"], report["pull_requests"]), ([], [row]))
