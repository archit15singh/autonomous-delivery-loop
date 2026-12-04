import unittest

from delivery.upstream_next import project, select_next


class NextStepTests(unittest.TestCase):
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
