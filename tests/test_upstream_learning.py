import unittest
from unittest.mock import patch

from delivery.upstream_learning import learn, review_evidence


def pull(repo, number, reviews=()):
    return {
        "id": str(number), "number": number, "url": f"https://github.com/{repo}/pull/{number}",
        "mergedAt": "2026-01-01T12:00:00Z", "repository": {"nameWithOwner": repo},
        "reviews": {"pageInfo": {"hasNextPage": False}, "nodes": list(reviews)},
    }


def review(login, kind="User", state="APPROVED"):
    return {"author": {"__typename": kind, "login": login},
            "submittedAt": "2026-01-01T11:00:00Z", "state": state}


class UpstreamLearningTests(unittest.TestCase):
    def test_review_frequency_excludes_author_bots_and_pending(self):
        item = pull("example/project", 1, [
            review("maintainer"), review("maintainer"), review("Author"),
            review("bot", "Bot"), review("draft", state="PENDING"),
        ])
        self.assertEqual(review_evidence(item, "author"), {"maintainer": 2})

    def test_ranks_reviewed_merges_and_respects_holds(self):
        items = [pull("active/unreviewed", 1), pull("active/reviewed", 2, [review("human")]),
                 pull("held/repo", 3), pull("author/owned", 4)]
        with (patch("delivery.upstream_learning.discover", return_value=items),
              patch("delivery.upstream_learning.activity", return_value=(4, True))):
            report = learn("author", 30, {"held"})
        self.assertEqual(report["discovered"], 4)
        self.assertEqual(report["excluded"], {"held/repo": 1, "author/owned": 1})
        self.assertEqual([row["repository"] for row in report["repositories"]],
                         ["active/reviewed", "active/unreviewed"])
