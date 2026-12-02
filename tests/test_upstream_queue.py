import unittest

from delivery.upstream_queue import build_queue


class UpstreamQueueTests(unittest.TestCase):
    def test_capacity_holds_and_promotion(self):
        roster = [f"https://github.com/example/repo/pull/{n:02}" for n in range(1, 35)]
        roster = [url.replace("/0", "/") for url in roster]
        board = [{"url": url, "state": "OPEN"} for url in roster]
        holds = {roster[-1]}
        learning = {"repositories": []}
        result = build_queue(board, roster, {}, learning, holds, {}, {})
        tiers = [row["tier"] for row in result["pull_requests"]]
        self.assertEqual(tiers.count("active"), 10)
        self.assertEqual(tiers.count("backburner"), 20)
        self.assertEqual(tiers.count("abandoned"), 3)
        self.assertEqual(tiers.count("held"), 1)
        top = result["pull_requests"][0]["url"]
        next_url = result["pull_requests"][10]["url"]
        next(row for row in board if row["url"] == top)["state"] = "MERGED"
        refreshed = build_queue(board, roster, {}, learning, holds, result, {})
        tiers = {row["url"]: row["tier"] for row in refreshed["pull_requests"]}
        self.assertEqual(tiers[top], "terminal")
        self.assertEqual(tiers[next_url], "active")

    def test_failed_refresh_cannot_replace_queue(self):
        url = "https://github.com/example/repo/pull/1"
        with self.assertRaisesRegex(ValueError, "incomplete PR evidence"):
            build_queue([{"url": url, "action": "lookup_failed"}], [url], {},
                        {"repositories": []}, set(), {}, {})
