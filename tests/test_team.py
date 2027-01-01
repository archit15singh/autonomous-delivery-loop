import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from delivery.pace.team import plan
from delivery.upstream_brief import version


class TeamTests(TestCase):
    def setUp(self):
        self.jobs = Path(self.enterContext(TemporaryDirectory()))
        repos = ["org/" + c for c in "abcdef"]
        self.data = dict(
            queue=dict(observed_at="2027-01-01T12:00:00Z", pull_requests=[]),
            proposals={}, focus=dict(repositories=[dict(repository=r) for r in repos]),
            coverage={r: dict(cursor="2027-01-01T11:00:00Z", open_prs=0, proposals="",
                              verified_window_merges=0, next_owner="ADL") for r in repos},
            portfolio=dict(repositories={r: dict(lane="discovery", reason="eligible",
                           ratings=dict(reputation=4, ai_infrastructure=4)) for r in repos}),
            learning=dict(repositories=[dict(repository="org/b", recent_reviewed_merges=3)]))
        self.data.update({"merge-paths": {}, "pass": {}})
        self.brief = dict(warnings=[], unfinished=[], holds=[], last={}, options=["x"])
        self.rows = [dict(repo="org/a", item="x", state="qualified", evidence="v")]

    def next_tasks(self, slots=6, busy=()):
        return plan(self.data, self.brief, self.jobs, self.rows, slots, busy)

    def test_independent_priority_and_capacity(self):
        self.assertEqual([(t["role"], t["repo"]) for t in self.next_tasks(2)],
                         [("implementation", "org/a"), ("discovery", "org/b")])
        self.assertEqual(len({t["repo"] for t in self.next_tasks()}), 6)
        with self.assertRaises(ValueError):
            self.next_tasks(0)

    def test_owner_lane_child_and_gate_exclusions(self):
        self.data["proposals"] = {"x": dict(repository="org/a"), "y": dict(repository="org/b")}
        self.brief.update(last=dict(choice="x"), holds=["org/d"])
        self.data["coverage"]["org/e"]["publication_gate"] = "personal"
        (self.jobs/"patch.running").write_text(json.dumps(dict(args=["worker", "--item", "y"])))
        self.assertEqual([r["repo"] for r in self.next_tasks(busy=["Org/C"])], ["org/f"])
        (self.jobs/"screen-z.ready").write_text(json.dumps(
            dict(args=["investigate"], packet='Read only\n[{"repo":"org/f"}]')))
        self.assertEqual(self.next_tasks(busy=["org/c"]), [])

    def test_refresh_not_repeated_and_new_evidence_can_wake(self):
        self.rows[0]["state"] = "refresh"
        self.data["coverage"]["org/a"]["open_prs"] = 1
        (self.jobs/("screen-" + version(["x", "v"]) + ".done")).touch()
        self.assertEqual(self.next_tasks(1)[0]["repo"], "org/b")
        self.rows[0]["evidence"] = "changed"
        self.assertEqual(self.next_tasks(1)[0]["role"], "follow-up")

    def test_stale_or_unreconciled_stops_assignment(self):
        for key in ["warnings", "unfinished"]:
            self.brief[key] = ["pending"]
            self.assertEqual(self.next_tasks(), [])
            self.brief[key] = []
        (self.jobs/"old.failed").touch()
        self.assertEqual(self.next_tasks(), [])
