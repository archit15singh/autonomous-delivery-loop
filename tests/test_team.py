import json
from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import patch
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
        self.backlog = {r: [dict(issue=f"https://github.com/{r}/issues/1", updated="2027-01-01T12:00:00Z",
                                 invited=False, maintainer=False, labels=[])] for r in repos}
        self.rows = [dict(repo="org/a", item="x", state="qualified", evidence="v")]

    def next_tasks(self, slots=6, busy=(), done=()):
        return plan(self.data, self.brief, self.jobs, self.rows, slots, busy, self.backlog, done)

    def test_independent_priority_and_capacity(self):
        self.assertEqual([(t["role"], t["repo"]) for t in self.next_tasks(2)],
                         [("implementation", "org/a"), ("discovery", "org/b")])
        self.assertEqual(len({t["repo"] for t in self.next_tasks()}), 6)
        with self.assertRaises(ValueError):
            self.next_tasks(0)

    def test_qualified_issues_keep_portfolio_order_across_prior_merges(self):
        self.rows.clear()
        self.data["coverage"]["org/a"].update(open_prs=1, verified_window_merges=1)
        self.data["portfolio"]["issues"] = {
            self.backlog[repo][0]["issue"]: dict(eligible=True, evidence="confirmed regression",
                ratings=dict(acceptance=value, depth=4, responsiveness=4, reproducibility=4))
            for repo, value in (("org/a", 5), ("org/b", 1))}
        self.backlog["org/b"][0]["invited"] = True
        self.assertEqual(self.next_tasks(1)[0]["repo"], "org/a")
        self.data["proposals"]["a"] = dict(repository="org/a", issue=self.backlog["org/a"][0]["issue"],
                                            state="published")
        self.assertEqual(self.next_tasks(1)[0]["repo"], "org/b")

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

    def test_no_blind_dispatch_and_reopen_only_changed_reports(self):
        self.rows.clear()
        self.backlog["org/f"][0]["invited"] = True
        task = self.next_tasks(1)[0]
        self.assertEqual(task["repo"], "org/f")
        done = {task["evidence"]}
        self.assertEqual(self.next_tasks(1, done=done)[0]["repo"], "org/b")
        self.backlog["org/f"][0]["updated"] = "2027-01-02T12:00:00Z"
        self.assertEqual(self.next_tasks(1, done=done)[0]["repo"], "org/f")
        self.brief["holds"].append(task["issue"])
        self.assertEqual(self.next_tasks(1)[0]["repo"], "org/b")
        self.backlog.clear()
        self.assertEqual(self.next_tasks(), [])

    def test_cpu_reproduction_beats_blind_search_and_respects_prior_work(self):
        self.rows.clear()
        self.backlog["org/c"][0]["body"] = "Reproduce on a GPU"
        self.backlog["org/d"][0]["body"] = "Reproduce on Linux"
        self.backlog["org/e"][0]["body"] = "Reproduce on Mac"
        self.data["coverage"]["org/d"]["next_action"] = "#1 already covered"
        task = self.next_tasks(1)[0]
        self.assertEqual((task["role"], task["repo"]), ("reproduction", "org/e"))

    def test_refill_reuses_snapshot_and_rejects_previous_claim(self):
        from delivery.pace import flow
        root = self.jobs
        jobs = root / "pace" / "jobs"
        jobs.mkdir(parents=True)
        snapshot = dict(claim="first", at=datetime.now(timezone.utc).isoformat(), repos=self.backlog)
        (jobs.parent / "leads.json").write_text(json.dumps(snapshot))
        control = dict(claimed_at="first")
        self.brief["observed_at"] = snapshot["at"]
        for name, value in [("active", root), ("owner_guard", nullcontext(control)), ("load", self.data),
                            ("build", self.brief), ("shortlist", [])]:
            self.enterContext(patch.object(flow, name, return_value=value))

        def call(*args):
            with patch("sys.argv", ["flow", "team", "--slots", "1", *args]), patch("builtins.print") as output:
                flow.main()
                return json.loads(output.call_args.args[0])

        first = call()
        self.assertFalse(first["refresh_intake"])
        second = call("--done", first["assignments"][0]["evidence"])
        self.assertEqual(first["standby"], second["assignments"])
        self.assertEqual(second, call())
        snapshot["pages"] = {"org/a": "cursor"}
        (jobs.parent / "leads.json").write_text(json.dumps(snapshot))
        self.assertFalse(call()["older"])
        keys = [version([r["issue"], r["updated"]]) for rows in self.backlog.values() for r in rows]
        exhausted = call(*(arg for key in keys for arg in ("--done", key)))
        self.assertEqual(exhausted["older"], ["org/a"])
        self.assertIn("--older", exhausted["next_wake"])
        self.assertFalse(call("--busy", "org/a")["older"])
        self.brief["last"] = dict(choice="intake", result=None)
        self.assertFalse(call()["older"])
        self.assertIn("Resume", call()["next_wake"])
        self.brief["last"] = {}
        self.brief["warnings"] = ["stale"]
        self.assertFalse(call()["older"])
        self.brief["warnings"] = []
        snapshot["failed"] = ["org/a"]
        (jobs.parent / "leads.json").write_text(json.dumps(snapshot))
        self.assertFalse(call()["older"])
        self.assertEqual(call()["retry"], ["org/a"])
        snapshot["failed"] = []
        snapshot["pages"] = {}
        (jobs.parent / "leads.json").write_text(json.dumps(snapshot))
        self.assertFalse(call()["older"])
        self.assertFalse(call()["refresh_intake"])
        control["claimed_at"] = "second"
        self.assertTrue(call()["refresh_intake"])
        self.assertFalse(call()["assignments"])

    def test_stale_or_unreconciled_stops_assignment(self):
        for key in ["warnings", "unfinished"]:
            self.brief[key] = ["pending"]
            self.assertEqual(self.next_tasks(), [])
            self.brief[key] = []
        (self.jobs/"old.failed").touch()
        self.assertEqual(self.next_tasks(), [])

    def test_retired_leads_explain_idle_slots(self):
        from collections import Counter
        from delivery.pace.flow import wake

        done = {version([lead["issue"], lead["updated"]]) for rows in self.backlog.values() for lead in rows}
        skipped = Counter()
        self.assertEqual(plan(self.data, self.brief, self.jobs, [], 6, [], self.backlog, done,
                              skipped=skipped), [])
        self.assertEqual(skipped, {"reviewed_lead": 6})
        self.assertIn("new issue", wake(self.brief, skipped))
        self.assertIn("Refresh intake", wake(self.brief, skipped, True))

    def test_updated_code_policy_excludes_staged_implementation(self):
        self.data["coverage"]["org/a"]["contribution_policy"] = dict(
            source="https://example.org/rules", checked_at="2027-01-01", requirements={"code": "prohibited"})
        self.assertNotIn("org/a", [row["repo"] for row in self.next_tasks()])
