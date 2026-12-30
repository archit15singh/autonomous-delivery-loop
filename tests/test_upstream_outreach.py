from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from delivery.upstream_next import read
from delivery.upstream_outreach import check_recent_manual_outreach, confirm_live, send, validate_batch


class OutreachTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://github.com/example/repo/pull/1"
        self.batch = {"login": "maintainer", "gate": "await_approval",
                      "pull_requests": [self.url], "heads": {self.url: "head"},
                      "body": "Could you approve this workflow, @maintainer?"}
        self.now = datetime.now(timezone.utc)

    def test_holds_and_recent_contact(self):
        with self.assertRaisesRegex(ValueError, "Engagement hold"):
            validate_batch(self.batch, {"example"}, [], self.now)
        earlier = {"batch": {**self.batch, "pull_requests": ["https://github.com/example/other/pull/2"]},
                   "at": (self.now - timedelta(days=3)).isoformat()}
        with self.assertRaisesRegex(ValueError, "within seven days"):
            validate_batch(self.batch, set(), [earlier], self.now)

    @patch("delivery.upstream_outreach.pages")
    @patch("delivery.upstream_outreach.gh_json")
    def test_manual_outreach_on_someone_elses_pr_counts(self, github, pages):
        github.side_effect = [
            {"login": "sender"},
            {"incomplete_results": False, "total_count": 1,
             "items": [{"html_url": self.url, "number": 1, "user": {"login": "other"}}]},
        ]
        pages.return_value = [{"body": "Could you look, @maintainer?", "user": {"login": "sender"},
                               "created_at": self.now.isoformat(), "html_url": self.url + "#issuecomment-1"}]
        with self.assertRaisesRegex(ValueError, "already mentioned"):
            check_recent_manual_outreach(self.batch, self.now)
        query = github.call_args.args[5]
        self.assertIn("commenter:sender", query)
        self.assertNotIn("author:sender", query)

    @patch("delivery.github.gh_json", return_value={"users": [], "teams": [{"slug": "bandit"}]})
    @patch("delivery.upstream_outreach.inspect_pr")
    @patch("delivery.upstream_outreach.gh_json")
    def test_preflight_rechecks_team_even_when_pr_summary_omits_it(self, github, inspect, _requests):
        github.return_value = {"requested_reviewers": [], "requested_teams": []}
        inspect.return_value = {"state": "OPEN", "draft": False, "head": "head",
                                "review": {"action": self.batch["gate"]}}
        with self.assertRaisesRegex(ValueError, "Review already requested"):
            confirm_live(self.batch)

    @patch("delivery.upstream_reviewers.gh_json")
    @patch("delivery.upstream_outreach.inspect_pr")
    @patch("delivery.upstream_outreach.gh_json")
    @patch("delivery.github.gh_json", return_value={"users": [], "teams": []})
    def test_live_preflight_checks_mentions_on_later_inline_pages(self, _requests, github, inspect, discussion):
        github.return_value = {"requested_reviewers": [], "requested_teams": []}
        inspect.return_value = {"state": "OPEN", "draft": False, "head": "head",
                                "review": {"action": self.batch["gate"]}}
        discussion.side_effect = [
            [[]], [[], [{"body": "@maintainer", "user": {"type": "User"}}]], [[]],
        ]
        with self.assertRaisesRegex(ValueError, "Existing outreach or human mention"):
            confirm_live(self.batch)
        self.assertEqual([call.args[-1] for call in discussion.call_args_list], [
            "repos/example/repo/pulls/1/reviews",
            "repos/example/repo/pulls/1/comments",
            "repos/example/repo/issues/1/comments",
        ])

    @patch("delivery.upstream_outreach.confirm_live")
    @patch("delivery.upstream_outreach.check_recent_manual_outreach")
    @patch("delivery.upstream_outreach.gh_json", side_effect=RuntimeError("uncertain HTTP result"))
    def test_uncertain_result_prevents_automatic_retry(self, github, _recent, _live):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            (state / "coverage.json").write_text(json.dumps({
                "example/repo": {"ci_requests": "welcome", "ci_guidance": "https://github.com/example/repo/issues/5"}
            }))
            with self.assertRaisesRegex(RuntimeError, "uncertain"):
                send(state, self.batch)
            self.assertEqual(read(state / "outreach-receipts.json", [])[0]["state"], "pending_confirmation")
            with self.assertRaisesRegex(ValueError, "recorded outreach attempt"):
                send(state, self.batch)
            self.assertEqual(github.call_count, 1)

    @patch("delivery.upstream_outreach.check_recent_manual_outreach", side_effect=AssertionError)
    def test_ci_request_stops_before_network_if_policy_missing_or_changed(self, recent):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            for policy in ('{}', '{"example/repo":{"ci_requests":"maintainer_managed"}}'):
                (state / "coverage.json").write_text(policy)
                with self.assertRaisesRegex(ValueError, "contact policy"):
                    send(state, self.batch)
            recent.assert_not_called()
            self.assertFalse((state / "outreach-receipts.json").exists())

    def test_scoped_preferences(self):
        from delivery.upstream_reviewers import contact_allowed
        record = {"ci_requests": "welcome", "ci_guidance": "https://github.com/example/repo/blob/main/CONTRIBUTING.md"}
        coverage = {"Example/Repo": record}
        def allowed(gate):
            return contact_allowed(coverage, self.url, gate, "Maintainer")

        self.assertTrue(allowed("await_approval"))
        record["ci_requests"] = "maintainer_managed"
        self.assertFalse(allowed("await_approval"))
        self.assertTrue(allowed("await_maintainer_review"))
        record["no_ping"] = ["maintainer"]
        self.assertFalse(allowed("await_maintainer_review"))
        self.assertTrue(contact_allowed(coverage, self.url, "await_maintainer_review", "other"))
        record["no_ping"] = ["*"]
        self.assertFalse(contact_allowed(coverage, self.url, "await_maintainer_review", "other"))
