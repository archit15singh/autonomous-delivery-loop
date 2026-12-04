import unittest
from unittest.mock import patch

from delivery.upstream_reviewers import discover, outreach_batches


class ReviewerDiscoveryTests(unittest.TestCase):
    @patch("delivery.upstream_reviewers.pages")
    @patch("delivery.upstream_reviewers.gh_json")
    def test_prefers_matching_reviewer_and_uses_merge_actor_as_fallback(self, gh_json, pages):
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

    def test_batches_workflow_requests_and_skips_existing_mentions(self):
        results = {
            f"https://github.com/example/repo/pull/{n}": {
                "gate": "await_approval", "already_tagged": False, "review_requested": False,
                "prior_mentions": ["maintainer"] if n == 3 else [],
                "candidates": [{"login": "maintainer"}],
            }
            for n in range(1, 4)
        }
        batches = outreach_batches(results)
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0]["pull_requests"], list(results)[:2])
