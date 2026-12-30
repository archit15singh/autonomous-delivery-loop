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

    def test_focus_does_not_fill_slots_with_outside_repositories(self):
        focus_pr = "https://github.com/example/focus/pull/1"
        other_pr = "https://github.com/example/other/pull/2"
        roster = [other_pr, focus_pr]
        board = [{"url": url, "state": "OPEN"} for url in roster]
        focus = {"review_at": "2099-01-01T00:00:00+00:00",
                 "repositories": [{"repository": "Example/Focus"}, {"repository": "example/empty"}]}
        report = build_queue(board, roster, {}, {"repositories": []}, set(), {},
                             {"example/other": 100000}, focus)
        tiers = {row["url"]: row["tier"] for row in report["pull_requests"]}
        self.assertEqual(tiers, {focus_pr: "active", other_pr: "backburner"})
        self.assertEqual(report["focus"]["repositories"][0]["active_prs"], [focus_pr])
        self.assertEqual(report["focus"]["repositories"][1]["active_prs"], [])
        self.assertFalse(report["focus"]["review_due"])

    def test_managed_portfolio_has_no_capacity_or_score_filter(self):
        roster = [f"https://github.com/example/repo/pull/{n}" for n in range(1, 46)]
        board = [dict(url=url, state="OPEN") for url in roster]
        board[-1]["state"] = "CLOSED"
        queue = build_queue(board, roster, {}, {"repositories": []}, {roster[0]}, {}, {}, managed=True)
        rows = queue["pull_requests"]
        self.assertEqual([row["tier"] for row in rows], ["held"] + ["tracked"] * 43 + ["terminal"])
        self.assertFalse(any("rank" in row or "priority" in row for row in rows))
