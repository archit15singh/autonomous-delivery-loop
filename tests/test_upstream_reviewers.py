import unittest
from unittest.mock import patch

from delivery.upstream_reviewers import discover, outreach_batches, reviewer_candidates


class ReviewerDiscoveryTests(unittest.TestCase):
    @patch("delivery.upstream_reviewers.pages")
    @patch("delivery.upstream_reviewers.gh_json")
    @patch("delivery.github.gh_json", return_value={"teams": [], "users": []})
    def test_prefers_matching_reviewer_and_uses_merge_actor_as_fallback(self, _requests, gh_json, pages):
        gh_json.return_value = {"state": "open", "draft": False, "head": {"sha": "head"},
                                "user": {"login": "author"}, "requested_reviewers": [],
                                "requested_teams": []}
        pages.side_effect = lambda endpoint: [{"filename": "docs/guide.md"}] if endpoint.endswith("/files") else []
        recent = {"url": "https://github.com/example/repo/pull/9", "mergedAt": "2026-12-04",
                  "mergedBy": {"login": "merger", "is_bot": False}}
        review = {"user": {"login": "reviewer", "type": "User"}, "author_association": "MEMBER",
                  "state": "APPROVED"}
        result = discover("example/repo", 1, "head", [(recent, {"docs"}, [review])])
        self.assertEqual([person["login"] for person in result["candidates"]], ["reviewer", "merger"])
        self.assertEqual(result["candidates"][1]["evidence"][0]["roles"], ["merge"])

    @patch("delivery.upstream_reviewers.pages", return_value=[])
    @patch("delivery.upstream_reviewers.gh_json")
    @patch("delivery.github.gh_json", return_value={"teams": [{"slug": "bandit"}], "users": []})
    def test_team_visible_only_on_review_request_endpoint_blocks_outreach(self, requests, github, _pages):
        github.return_value = {"state": "open", "draft": False, "head": {"sha": "head"},
                               "user": {"login": "author"}, "requested_reviewers": [], "requested_teams": []}
        result = discover("kayak/pypika", 3613, "head", [])
        self.assertTrue(result["review_requested"])
        requests.assert_called_with("api", "repos/kayak/pypika/pulls/3613/requested_reviewers")

    def test_batches_workflow_requests_and_skips_existing_mentions(self):
        results = {
            f"https://github.com/example/repo/pull/{n}": {
                "gate": "await_approval", "already_tagged": False, "review_requested": False,
                "prior_mentions": ["maintainer"] if n == 3 else [],
                "candidates": [{"login": "maintainer"}],
            }
            for n in range(1, 4)
        }
        self.assertEqual(outreach_batches(results), [])
        policy = {"ci_requests": "welcome", "ci_guidance": "https://github.com/example/repo/issues/5"}
        batches = outreach_batches(results, {"example/repo": policy})
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0]["pull_requests"], list(results)[:2])

    @patch("delivery.upstream_reviewers.discover", return_value={"candidates": []})
    @patch("delivery.upstream_reviewers.repository_history", return_value=[])
    def test_cache_is_per_pr_and_rechecks_only_changed_inputs(self, history, discover):
        pending = [{"url": f"https://github.com/example/repo/pull/{number}", "head": "a",
                    "ci_action": "await_maintainer_review", "updated_at": "first"}
                   for number in (1, 2)]
        cached = reviewer_candidates(pending, {}, 100)
        self.assertEqual((history.call_count, discover.call_count), (1, 2))
        self.assertEqual(reviewer_candidates(pending, cached, 200), cached)
        self.assertEqual((history.call_count, discover.call_count), (1, 2))
        pending[1]["updated_at"] = "second"
        refreshed = reviewer_candidates(pending, cached, 300)
        self.assertEqual((history.call_count, discover.call_count), (2, 3))
        self.assertEqual(refreshed[pending[0]["url"]]["observed_at"], 100)
        self.assertEqual(refreshed[pending[1]["url"]]["observed_at"], 300)

    def test_human_only_comments_override_contact_preference(self):
        from delivery.upstream_reviewers import GATES, contact_allowed
        note = dict(source="https://example.org/rules", checked_at="2027-01-01",
                    requirements={"comments": "human_required"})
        row = dict(contribution_policy=note, ci_requests="welcome", ci_guidance="https://example.org/ci")
        for gate in GATES:
            self.assertFalse(contact_allowed({"org/repo": row}, "https://github.com/org/repo/pull/1", gate, "a"))
