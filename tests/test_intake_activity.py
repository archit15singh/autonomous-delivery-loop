import unittest

from delivery.intake_activity import changes, partition, query, lead, fetch


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.names = ["org/repo", "org/cla", "other/agent", "org/pr", "org/human"]
        self.focus = {"repositories": [{"repository": name} for name in self.names]}
        self.ledger = {name: dict(cursor="2026-12-23T08:40:26.700000+00:00", open_prs=0,
                                  proposals="", verified_window_merges=0, next_owner="ADL")
                       for name in self.names}

    def test_full_roster_survives_with_personal_and_held_projects_out_of_query(self):
        self.ledger["org/cla"]["publication_gate"] = "personal"
        self.ledger["org/pr"]["open_prs"] = 1
        self.ledger["org/human"]["next_owner"] = "human contributor"
        groups = partition(self.focus, self.ledger, {"other"})
        self.assertEqual(groups["discovery"], ["org/repo"])
        self.assertEqual(groups["represented"], ["org/pr"])
        self.assertEqual(groups["recheck"], ["org/cla", "other/agent", "org/human"])
        self.assertNotIn("other", query(groups["discovery"]))
        del self.ledger["org/pr"]
        with self.assertRaises(ValueError):
            partition(self.focus, self.ledger, set())

    def test_match_rest_overlap_at_cursor_second_and_distinguish_pr_only(self):
        issue = dict(updatedAt="2026-12-23T08:40:25Z")
        pr = dict(updatedAt="2026-12-23T08:40:26Z")
        row = dict(nameWithOwner="Org/Repo", issues={"nodes": [issue]}, pullRequests={"nodes": [pr]})
        response = {"data": {"r0": row}}
        self.assertEqual(changes(["org/repo"], self.ledger, response), {"org/repo": {"pullRequests": pr}})
        row["pullRequests"]["nodes"] = []
        self.assertEqual(changes(["org/repo"], self.ledger, response), {"org/repo": {}})
        row["nameWithOwner"] = "elsewhere/repo"
        with self.assertRaises(ValueError):
            changes(["org/repo"], self.ledger, response)
        with self.assertRaises(ValueError):
            changes(["org/repo"], self.ledger, {"errors": ["partial"]})

    def test_recent_open_issues_survive_a_newer_closed_issue(self):
        old = dict(updatedAt="2026-12-23T08:40:25Z")
        fresh = dict(updatedAt="2026-12-23T08:40:26Z", state="OPEN")
        latest = dict(updatedAt="2026-12-23T08:40:27Z", state="CLOSED")
        row = dict(nameWithOwner="org/repo", issues=dict(nodes=[latest]),
                   recent=dict(nodes=[fresh, old]), pullRequests=dict(nodes=[]))
        result = changes(["org/repo"], self.ledger, {"data": {"r0": row}})
        self.assertEqual(result["org/repo"], dict(issues=latest, recent=[fresh]))

    def test_shared_evidence_excludes_competing_work_and_hardware(self):
        issue = dict(url="https://github.com/org/repo/issues/1", state="OPEN", title="Parser regression",
                     updatedAt="2026-12-23T08:40:25Z", bodyText="input", authorAssociation="NONE",
                     labels=dict(nodes=[dict(name="Help Wanted")]), comments=dict(nodes=[]),
                     assignees=dict(totalCount=0), closedByPullRequestsReferences=dict(totalCount=0))
        self.assertTrue(lead("org/repo", issue)["invited"])
        for change in [dict(title="CUDA kernel"), dict(assignees=dict(totalCount=1)),
                       dict(closedByPullRequestsReferences=dict(totalCount=1)), dict(state="CLOSED"),
                       dict(comments=dict(nodes=[dict(bodyText="I’m working on this")]))]:
            self.assertIsNone(lead("org/repo", issue | change))
        source = dict(nameWithOwner="org/repo", issues=dict(nodes=[]), pullRequests=dict(nodes=[]),
                      recent=dict(nodes=[issue]))
        import json
        from unittest.mock import patch
        backlog = {}
        with patch("delivery.intake_activity.subprocess.check_output",
                   return_value=json.dumps(dict(data=dict(r0=source)))) as api:
            self.assertEqual(fetch(["org/repo"], self.ledger, backlog), {"org/repo": {}})
            self.assertIn("comments(last:3)", api.call_args.args[0][-1])
        self.assertEqual(backlog["org/repo"][0]["body"], "input")

    def test_candidate_only_history_does_not_hide_independent_issues(self):
        row = self.ledger["org/repo"]
        row["proposals"] = "proposal:a proposal:b"
        proposals = {key: dict(repository="org/repo", state=state)
                     for key, state in zip(row["proposals"].split(), ["candidate", "dropped"])}

        def group():
            groups = partition(self.focus, self.ledger, set(), proposals)
            return [name for name, repos in groups.items() if "org/repo" in repos]

        self.assertEqual(group(), ["discovery"])
        row["publication_gate"] = "personal"
        self.assertEqual(group(), ["recheck"])
        del row["publication_gate"]
        row["next_owner"] = "operator"
        self.assertEqual(group(), ["recheck"])
        row["next_owner"] = "ADL"
        for state in ("qualified", "verification", "ready", "published", "unknown"):
            proposals["proposal:b"]["state"] = state
            self.assertEqual(group(), ["represented"])
        proposals["proposal:b"].update(state="candidate", repository="other/agent")
        self.assertEqual(group(), ["represented"])
        del proposals["proposal:b"]
        self.assertEqual(group(), ["represented"])
