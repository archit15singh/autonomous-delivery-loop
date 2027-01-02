import re
import unittest
from unittest.mock import patch
import json

from delivery.intake_activity import fetch, partition
from delivery.portfolio import progress, rank, score


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.profiles = {f"org/r{i}": dict(lane="discovery", reason="Policy checked",
                         organization="org", domain="inference", priority=True,
                         ratings=dict(reputation=5, ai_infrastructure=4)) for i in range(250)}
        self.focus = dict(started_at="2026-12-20T00:00:00+05:30", review_at="2026-12-29T00:00:00+05:30",
                          repositories=[dict(repository=r) for r in self.profiles])
        self.ledger = {r: dict(cursor="2026-12-20T00:00:00Z", next_owner="ADL") for r in self.profiles}
        self.url = "https://github.com/org/r1/issues/7"
        self.lead = dict(eligible=True, evidence="Maintainer request and local regression",
                         ratings=dict(depth=5, acceptance=4, responsiveness=3, reproducibility=2))
        self.config = dict(repositories=self.profiles, issues={self.url: self.lead})

    def queues(self, *holds):
        return rank(self.focus, self.ledger, set(holds), self.config)

    def test_no_global_hourly_wait(self):
        from delivery.portfolio import intake
        rows = [dict(repository=f"org/r{i}", url=f"https://github.com/org/r{i}/pull/1",
                     state="OPEN", created_at="2026-12-30T11:30:00Z") for i in range(4)]
        queue = dict(observed_at="2026-12-30T12:00:00Z", pull_requests=rows)
        queues, due = intake(self.focus, self.ledger, set(), self.config, queue, {}, {}, {})
        self.assertIsNone(due)
        self.assertEqual(queues["autonomous"][0]["issue"], self.url)

    def test_acceptance_and_response_outweigh_brand(self):
        self.assertGreater(score(dict(acceptance=5, responsiveness=5)),
                           score(dict(reputation=5, ai_infrastructure=5)))

    def test_estimated_effort_breaks_comparable_issue_ties(self):
        self.lead["estimated_minutes"] = 90
        quick = self.url[:-1] + "8"
        self.config["issues"][quick] = dict(self.lead, estimated_minutes=20)
        self.assertEqual(self.queues()["autonomous"][0]["issue"], quick)
        self.lead["estimated_minutes"] = -1
        with self.assertRaises(ValueError):
            self.queues()

    def test_weighted_issue_priority_and_rotation(self):
        self.ledger["org/r5"]["cursor"] = "2026-12-18T00:00:00Z"
        self.profiles["org/r6"]["ratings"]["ai_infrastructure"] = 5
        self.config["issues"][self.url[:-1]+"8"] = dict(
            self.lead, ratings=dict(self.lead["ratings"], depth=4))
        q = self.queues()
        self.assertEqual([r["repository"] for r in q["discovery"][:2]], ["org/r6", "org/r5"])
        self.assertEqual([r["score"] for r in q["autonomous"]], [80, 76])
        self.assertEqual(q["autonomous"][0]["issue"], self.url)
        self.assertEqual(score({}), 0)
        for invalid in (6, -1, True, 3.5):
            with self.assertRaises(ValueError):
                score(dict(depth=invalid))

    def test_substantial_work_beats_easy_brand_wins(self):
        self.profiles["org/r1"]["ratings"] = dict(reputation=2, ai_infrastructure=2)
        for i, kind, depth in [(2, "documentation", 5), (3, "implementation", 2),
                               (4, "testing", 3)]:
            self.config["issues"][f"https://github.com/org/r{i}/issues/1"] = dict(
                self.lead, work_type=kind, ratings=dict(self.lead["ratings"], depth=depth))
        rows = self.queues()["autonomous"]
        self.assertEqual([r["repository"] for r in rows], ["org/r1", "org/r4", "org/r2", "org/r3"])
        self.assertLess(rows[0]["score"], rows[1]["score"])
        self.assertEqual([r["priority"] for r in rows], ["substantial", "standard", "fallback", "fallback"])
        self.assertEqual(self.queues("org/r1")["autonomous"][0]["priority"], "standard")

    def test_oldest_cursor_first_across_timezones(self):
        for row in self.ledger.values():
            row.update(cursor="2026-12-23T04:00:00Z", proposals="", open_prs=0, verified_window_merges=0)
        self.ledger["org/r9"]["cursor"] = "2026-12-23T09:00:00+05:30"
        self.assertEqual(self.queues()["discovery"][0]["repository"], "org/r9")
        self.assertEqual(partition(self.focus, self.ledger, set())["discovery"][0], "org/r9")

    def test_tiers_promote_qualified_leads_and_preserve_gates(self):
        self.config["tier_sizes"] = [50, 200, 250]
        for i in range(250, 500):
            repo = f"org/r{i}"
            self.profiles[repo] = self.profiles["org/r0"].copy()
            self.ledger[repo] = self.ledger["org/r0"].copy()
            self.focus["repositories"].append(dict(repository=repo))
        self.ledger["org/r498"].update(open_prs=1, publication_gate="personal review")
        self.profiles["org/r499"]["outside_merges_sampled"] = 12
        q = self.queues()
        self.assertEqual([r["repository"] for r in q["discovery"][:2]], ["org/r1", "org/r499"])
        self.assertEqual(q["human_review"][0]["tier"], 2)
        self.assertEqual([sum(r["tier"] == t for r in q["discovery"] + q["human_review"])
                          for t in (1, 2, 3)], [50, 200, 250])
        lead = q["discovery"][-1]["repository"]
        self.config["issues"][f"https://github.com/{lead}/issues/8"] = self.lead
        self.assertEqual(self.queues()["discovery"][1]["repository"], lead)
        self.assertFalse(any(x["repository"] == lead for x in self.queues(lead)["autonomous"]))
        self.focus["repositories"].append(dict(repository="another/project"))
        self.profiles["another/project"] = self.profiles["org/r0"].copy()
        self.ledger["another/project"] = self.ledger["org/r0"].copy()
        grown = self.queues()
        self.assertEqual(sum(r["tier"] == 3 for r in grown["discovery"]), 251)
        self.config["tier_sizes"] = [50, -1, 250]
        with self.assertRaises(ValueError):
            self.queues()

    def test_preferred_organization_breaks_only_discovery_ties(self):
        self.config.update(tier_sizes=[3, 47, 200], preferred_organizations=["Preferred"])
        self.profiles["org/r8"].update(organization="Preferred")
        self.profiles["org/r9"].update(outside_merges_sampled=20)
        self.profiles["org/r2"]["ratings"]["ai_infrastructure"] = 5
        order = [x["repository"] for x in self.queues()["discovery"]]
        self.assertEqual(order[:4], ["org/r1", "org/r2", "org/r8", "org/r9"])
        self.assertEqual(self.queues("org/r8")["discovery"][2]["repository"], "org/r9")
        self.assertEqual(self.queues()["autonomous"][0]["score"], 80)

    def test_gates_win_over_rank(self):
        self.assertEqual(len(self.queues("org")["watchlist"]), 250)
        self.assertFalse(self.queues("org/r1")["autonomous"])
        self.profiles["org/r1"]["lane"] = "watchlist"
        self.assertFalse(self.queues()["autonomous"])
        self.profiles["org/r1"]["lane"] = "discovery"
        self.ledger["org/r1"]["publication_gate"] = "human"
        self.assertEqual(len(self.queues()["human_review"]), 1)
        self.assertFalse(self.queues()["autonomous"])
        del self.ledger["org/r1"]["publication_gate"]
        self.ledger["org/r1"].update(next_owner="human", open_prs=1)
        self.assertFalse(self.queues()["autonomous"])
        self.ledger["org/r1"]["next_owner"] = "ADL"
        self.lead["eligible"] = False
        self.assertFalse(self.queues()["autonomous"])
        self.lead["eligible"] = True
        self.lead["ratings"]["depth"] = 0
        self.assertFalse(self.queues()["autonomous"])
        self.lead["evidence"] = ""
        with self.assertRaises(ValueError):
            self.queues()

    def test_reject_drift_and_unscoped_leads(self):
        self.config["issues"]["https://github.com/elsewhere/r/issues/2"] = self.lead
        with self.assertRaises(ValueError):
            self.queues()
        self.config["issues"].clear()
        self.focus["repositories"].append(dict(repository="ORG/R1"))
        with self.assertRaises(ValueError):
            self.queues()

    @patch("delivery.intake_activity.subprocess.check_output")
    def test_batched_250(self, api):
        def response(args):
            query = args[-1]
            self.assertLessEqual(query.count("nameWithOwner"), 20)
            return json.dumps({"data": {f"r{i}": dict(nameWithOwner="org/"+name,
                              issues=dict(nodes=[]), pullRequests=dict(nodes=[]))
                              for i, name in enumerate(re.findall('name:"(r[0-9]+)"', query))}})
        api.side_effect = response
        self.assertEqual(len(fetch(list(self.ledger), self.ledger)), 250)
        self.assertEqual(api.call_count, 13)

    def test_window_metrics_deduplicate_and_keep_unclassified(self):
        audit = dict(started_at=self.focus["started_at"], cutoff=self.focus["review_at"],
                     observed_at="2026-12-28T00:00:00Z", preview=True,
                     repositories=[dict(repository=r, opened=[], merged=[]) for r in self.profiles])
        pr = dict(url="https://github.com/org/r0/pull/1", merged_at="2026-12-21T20:00:00Z", commit="abc")
        audit["repositories"][0].update(opened=[pr, dict(url=pr["url"]+"2")], merged=[pr, pr])
        self.config["work_types"] = {pr["url"]: "testing"}
        baseline = progress(self.focus, self.config, audit)
        self.assertEqual(baseline["implementation_or_testing_percent"], 50)
        self.assertEqual(baseline["substantive_percent"], 0)
        self.assertEqual(baseline["missing_depth"], 2)
        self.config["work_types"][pr["url"]+"2"] = "documentation"
        self.config["work_depths"] = {pr["url"]: 4, pr["url"]+"2": 5}
        result = progress(self.focus, self.config, audit)
        self.assertEqual(result["substantive_merges"], 1)
        self.assertEqual(result["daily_merges"], {"2026-12-22": 1})
        self.assertEqual(result["merges_by_domain"], {"inference": 1})
        self.assertEqual(result["priority_merges"], 1)
        self.assertEqual(result["substantive_percent"], 50)
        self.assertEqual(result["above_concentration_target"], {"org/r0": 100})
        pr["commit"] = ""
        with self.assertRaises(ValueError):
            progress(self.focus, self.config, audit)

    def test_policy_is_scoped_and_never_overrides_holds(self):
        from delivery.contribution_policy import restriction
        row = self.ledger["org/r1"]
        rules = {"code": "allowed", "pr_description": "human_required"}
        row["contribution_policy"] = dict(source="https://example.org/rules",
                                           checked_at="2027-01-01", requirements=rules)
        self.assertFalse(self.queues()["autonomous"])
        self.assertIsNone(restriction(row, "code"))
        self.assertIn("pr_description", self.queues()["human_review"][0]["reason"])
        rules.update(pr_description="no_rule", comments="prohibited")
        self.assertTrue(self.queues()["autonomous"])
        self.assertFalse(self.queues("org/r1")["autonomous"])
        for field in ("certification", "disclosure", "code"):
            rules[field] = "required"
            self.assertFalse(self.queues()["autonomous"])
            del rules[field]
        row["publication_gate"] = "existing hold"
        self.assertEqual(restriction(row, "code"), "existing hold")
        del row["publication_gate"]
        del row["contribution_policy"]["source"]
        self.assertFalse(self.queues()["autonomous"])


class StrategyTests(unittest.TestCase):
    def test_pressure_repeat_depth_and_hold(self):
        fixture = PortfolioTests()
        fixture.setUp()
        config = fixture.config
        for i in (2, 3, 4):
            config["issues"][fixture.url.replace("r1", f"r{i}")] = dict(fixture.lead, work_type="testing", test_evidence="reproducer")
        evidence = {"org/r2": dict(unanswered=2), "org/r3": dict(reviewed_merges=2, response_percent=75),
                    "org/r4": dict(reviewed_merges=9)}
        q = rank(fixture.focus, fixture.ledger, {"org/r4"}, config, evidence)
        self.assertEqual([r["repository"] for r in q["autonomous"]], ["org/r3", "org/r1"])
        self.assertEqual(q["discovery"][0]["repository"], "org/r3")
        self.assertEqual(q["cooldown"][0]["repository"], "org/r2")
        self.assertEqual(q["watchlist"][0]["repository"], "org/r4")
        self.assertEqual(sum(len(q[k]) for k in ("discovery","cooldown","watchlist")), 250)
