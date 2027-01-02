from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from delivery.pace import flow, meter
from tests import test_campaign


class FlowTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.state = Path(tmp)
        self.jobs = self.state / "pace/jobs"
        self.jobs.mkdir(parents=True)
        self.repo = "a/b"
        self.url = "https://github.com/a/b/pull/1"
        self.data = dict(queue=dict(pull_requests=[dict(repository=self.repo, url=self.url)]),
                         proposals={}, coverage={self.repo: dict(next_owner="ADL")},
                         portfolio=dict(repositories={self.repo: dict(lane="discovery")}))
        self.item = dict(owner="contributor", state="ci_failed", gates=["ci_failed"])
        self.brief = dict(warnings=[], unfinished=[], last={}, review=[self.url], decisions=[],
                          items={self.url: self.item}, versions={self.url: "1"}, holds=[], scope=[self.repo])

    def test_existing_repair_before_qualified_patch(self):
        key = "proposal:other"
        self.data["proposals"][key] = dict(id=key, repository=self.repo)
        self.brief["review"].insert(0, key)
        self.brief["items"][key] = dict(owner="contributor", state="qualified")
        self.brief["versions"][key] = "v"
        self.assertEqual([row["item"] for row in flow.shortlist(self.data, self.brief)], [self.url, key])

    def test_cached_until_evidence_changes(self):
        with patch.object(flow, "load", return_value=self.data), patch.object(flow, "build", return_value=self.brief):
            def run():
                return flow.screen(self.state, {"claimed_at": "claim"})
            name = run()
            job = self.jobs / (name + ".ready")
            self.assertEqual(json.loads(job.read_text())["args"], ["investigate"])
            self.assertIsNone(run())
            job.rename(job.with_suffix(".done"))
            self.assertIsNone(run())
            self.brief["versions"][self.url] = "2"
            self.assertNotEqual(run(), name)

    def test_no_screen_when_blocked_or_overlapping(self):
        for change in (dict(warnings=["stale"]), dict(unfinished=[{}]), dict(holds=["a"]),
                       dict(decisions=[self.url]), dict(last={"choice": self.url}), dict(review=[])):
            self.assertFalse(flow.shortlist(self.data, self.brief | change))
        self.data["coverage"][self.repo]["next_owner"] = "maintainer"
        self.assertFalse(flow.shortlist(self.data, self.brief))
        self.data["coverage"][self.repo]["next_owner"] = "ADL"
        self.item["gates"].append("workflow_approval")
        self.assertFalse(flow.shortlist(self.data, self.brief))

    def test_open_unassigned_only(self):
        issue = dict(state="OPEN", title="regression", url="https://github.com/a/b/issues/1",
                     assignees=dict(totalCount=0), closedByPullRequestsReferences=dict(totalCount=0),
                     labels=dict(nodes=[]), comments=dict(nodes=[]), updatedAt="now",
                     bodyText="", authorAssociation="NONE")
        def rows():
            return flow.shortlist(self.data, self.brief | dict(review=[]), {"a/b": {"recent": [issue]}})
        self.data["coverage"][self.repo].update(open_prs=1, verified_window_merges=1)
        self.assertEqual(rows()[0]["state"], "screen")
        self.data["proposals"] = {"p": dict(id="p", repository=self.repo, issue=issue["url"], state="published")}
        self.assertFalse(rows())
        self.data["proposals"].clear()
        self.data["coverage"][self.repo]["next_action"] = "#1 waiting"
        self.assertFalse(rows())
        self.data["coverage"][self.repo]["next_action"] = ""
        issue["comments"]["nodes"] = [dict(bodyText="I am working on this")]
        self.assertFalse(rows())
        issue["comments"]["nodes"] = []
        issue["assignees"]["totalCount"] = 1
        self.assertFalse(rows())
        issue.update(state="CLOSED", assignees=dict(totalCount=0))
        self.assertFalse(rows())

    def test_screen_multiple_changes_skip_linked_and_cache_by_issue(self):
        issues = [dict(state="OPEN", title="regression", url=f"https://github.com/a/b/issues/{i}",
                       labels=dict(nodes=[]), comments=dict(nodes=[]), updatedAt="now",
                       bodyText="", authorAssociation="NONE",
                       assignees=dict(totalCount=0), closedByPullRequestsReferences=dict(totalCount=0))
                  for i in range(12)]
        issues[0]["closedByPullRequestsReferences"]["totalCount"] = 1
        issues[1]["assignees"]["totalCount"] = 1
        issues[-1]["labels"] = dict(nodes=[dict(name="help wanted")])
        delta = dict(recent=issues)
        rows = flow.shortlist(self.data, self.brief | dict(review=[]), {self.repo: delta})
        self.assertEqual(rows[0]["item"], issues[-1]["url"])
        self.assertEqual({r["item"] for r in rows}, {i["url"] for i in issues[2:]})
        with patch.object(flow, "load", return_value=self.data), patch.object(flow, "build", return_value=self.brief):
            def run():
                return flow.screen(self.state, {"claimed_at": "claim"}, {self.repo: delta})
            self.assertTrue(run())
            jobs = list(self.jobs.glob("*.ready"))
            self.assertEqual(len(jobs), 3)
            for job in jobs:
                job.rename(job.with_suffix(".done"))
            delta["pullRequests"] = dict(url="unrelated")
            self.assertIsNone(run())
            issues[2]["title"] = "new evidence"
            self.assertTrue(run())
            self.assertEqual(len(list(self.jobs.glob("*.ready"))), 1)

    def test_pass_duration_from_intent_to_result(self):
        c = test_campaign.CampaignTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.claim("start")
        begin = datetime.now(timezone.utc)
        c.note("intake", "--stage", "discovery")
        c.note("intake", "--result", "checked", "--cleanup", "no scratch")
        self.assertIn("discovery", meter.stage_times(c.state, begin))
        self.assertFalse(meter.stage_times(c.state, datetime.now(timezone.utc)))
