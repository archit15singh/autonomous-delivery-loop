from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from delivery.upstream_ci import attach_local_replay, ci_failures, inspect_prs, next_action, review_action, rollup_signal, signal


URL = "https://github.com/owner/project/pull/123"
HEAD = "a" * 40


class UpstreamCITests(unittest.TestCase):
    def setUp(self):
        self.pr = {
            "reviewDecision": "", "updatedAt": "2026-11-21T09:00:00Z",
            "state": "OPEN", "isDraft": False, "headRefOid": HEAD,
            "baseRefOid": "b" * 40, "headRefName": "fix",
            "baseRefName": "main", "closingIssuesReferences": [],
            "headRepository": {"nameWithOwner": "author/project"},
            "statusCheckRollup": [{"context": "Docs", "state": "SUCCESS"}],
        }

    def run_data(self, number, state, **changes):
        return {
            "head_sha": HEAD, "head_branch": "fix",
            "head_repository": {"full_name": "author/project"},
            "pull_requests": [], "workflow_id": 1, "run_number": number,
            "name": "CI", "conclusion": state, "status": "completed",
            "html_url": f"https://github.com/owner/project/actions/runs/{number}",
            **changes,
        }

    @patch("delivery.upstream_ci.gh_json")
    def test_approval_missing_from_pr_rollup_is_visible(self, github):
        github.side_effect = [self.pr, [{"workflow_runs": [self.run_data(1, "action_required")]}]]
        record, = inspect_prs([URL, URL])
        self.assertEqual(record["action"], "await_approval")
        self.assertEqual(record["head"], HEAD)
        self.assertEqual(github.call_count, 2)
        self.assertIn(f"head_sha={HEAD}&event=pull_request", github.call_args.args[-1])

    @patch("delivery.upstream_ci.gh_json")
    def test_uses_latest_workflow_for_this_pr_and_head(self, github):
        old = self.run_data(1, "failure")
        success = self.run_data(2, "success")
        other = [
            self.run_data(3, "failure", head_sha="c" * 40),
            self.run_data(4, "failure", head_branch="elsewhere"),
            self.run_data(5, "failure", pull_requests=[{"number": 456}]),
            self.run_data(6, "failure", head_repository={"full_name": "other/project"}),
        ]
        github.side_effect = [self.pr, [{"workflow_runs": other + [success]}, {"workflow_runs": [old]}]]
        record, = inspect_prs([URL])
        self.assertEqual(record["action"], "checks_passed")
        self.assertEqual(len(record["signals"]), 2)

    @patch("delivery.upstream_ci.gh_json")
    def test_lookup_error_cannot_pass(self, github):
        github.side_effect = [self.pr, OSError("no access")]
        record, = inspect_prs([URL])
        self.assertEqual(record["action"], "lookup_failed")

    @patch("delivery.upstream_ci.gh_json")
    def test_merged_pr_includes_discussion_without_ci_requests(self, github):
        merged = {**self.pr, "body": "An explanation", "state": "MERGED", "mergedAt": "2026-11-21T08:00:00Z",
                  "mergedBy": {"login": "maintainer"}, "mergeCommit": {"oid": "c" * 40}}
        github.side_effect = [merged, [[]], [[]], [[]], merged]
        record, = inspect_prs([URL], discussion=True, previous=[{**merged, "url": URL, "state": "MERGED",
            "action": "closed", "signals": [], "head": HEAD, "base": HEAD, "merge_commit": HEAD,
            "observed_at": datetime.now(timezone.utc).isoformat()}])
        self.assertEqual(record["action"], "closed")
        self.assertEqual(record["merged_by"], "maintainer")
        self.assertEqual(record["merge_commit"], "c" * 40)
        self.assertEqual(record["review"]["discussion"]["entries"], [])
        self.assertEqual(record["review"]["discussion"]["description"], "An explanation")
        self.assertFalse(any("actions/runs" in call.args[-1] for call in github.call_args_list))

    @patch("delivery.upstream_ci.gh_json")
    def test_merged_pr_needs_no_further_ci_requests(self, github):
        github.return_value = {**self.pr, "state": "MERGED", "mergedAt": "2026-11-21T08:00:00Z",
                               "mergedBy": {"login": "maintainer"}, "mergeCommit": {"oid": "c" * 40}}
        record, = inspect_prs([URL], review=True)
        self.assertEqual(record["action"], "closed")
        self.assertEqual(record["merged_by"], "maintainer")
        self.assertEqual(record["merge_commit"], "c" * 40)
        github.assert_called_once()

    @patch("delivery.upstream_ci.gh_json")
    def test_recent_merged_row_reuses_observation_without_reusing_open_data(self, github):
        observed = datetime.now(timezone.utc)
        merged = {"url": URL, "head": HEAD, "base": "b" * 40, "merge_commit": "c" * 40,
                  "state": "MERGED", "action": "closed", "signals": [],
                  "observed_at": observed.isoformat()}
        (cached,) = inspect_prs([URL], review=True, previous=[merged])
        self.assertEqual(cached["observation"], "cached_merge")
        self.assertEqual(cached["observed_at"], merged["observed_at"])
        github.assert_not_called()

        for previous in ({**merged, "state": "OPEN"},
                         {**merged, "observed_at": (observed - timedelta(days=2)).isoformat()}):
            with self.subTest(previous=previous):
                github.side_effect = [self.pr, []]
                (fresh,) = inspect_prs([URL], previous=[previous])
                self.assertEqual(fresh["state"], "OPEN")
                self.assertNotIn("observation", fresh)
        self.assertEqual(github.call_count, 4)

    def test_failure_pending_and_missing_evidence(self):
        cases = [
            (["action_required", "timed_out"], "investigate_failure"),
            (["success", "queued"], "wait_for_ci"),
            (["success", "cancelled"], "inspect_missing_evidence"),
            (["skipped", "neutral"], "inspect_missing_evidence"),
            ([], "inspect_missing_evidence"),
        ]
        for states, expected in cases:
            with self.subTest(states=states):
                self.assertEqual(next_action([signal("check", state, None) for state in states]), expected)

    def test_dco_signoff_is_separate_from_workflow_approval_and_failures(self):
        approval = signal("CI", "action_required", None)
        dco = rollup_signal({"name": "DCO", "conclusion": "ACTION_REQUIRED"})
        failed_dco = rollup_signal({"name": "DCO", "conclusion": "FAILURE"})
        failed_test = signal("CI", "failure", None)
        self.assertEqual(next_action([dco, approval]), "await_author_signoff")
        self.assertEqual(next_action([failed_dco]), "await_author_signoff")
        self.assertEqual(next_action([failed_dco, failed_test]), "investigate_failure")
        self.assertEqual(ci_failures([failed_dco, failed_test]), [failed_test])
        self.assertEqual(next_action([signal("DCO", "success", None), approval]), "await_approval")
        self.assertEqual(next_action([signal("DCO", "action_required", None)]), "await_approval")

    def test_local_replay_keeps_head_and_baseline_evidence_separate_from_ci(self):
        baseline = "b" * 40
        scan = {"url": URL, "head": HEAD, "base": baseline, "state": "OPEN",
                "action": "checks_passed"}
        verified = {"id": "original", "pr": URL.upper(), "head": HEAD, "base": baseline,
                    "finished_at": "2026-11-21T10:00:00+00:00", "outcome": {"readiness": "verified"}}
        rows = [dict(scan), {**scan, "base": "c" * 40}, {**scan, "head": "d" * 40},
                {**scan, "url": URL + "4"}, {**scan, "state": "MERGED"},
                {"url": URL, "action": "lookup_failed"}]
        attach_local_replay(rows, [verified])
        self.assertEqual([row.get("local_replay", {}).get("status") for row in rows],
                         ["verified", "baseline_needs_replay", "head_needs_replay",
                          "unindexed", None, None])
        self.assertEqual(rows[0]["local_replay"]["run_id"], "original")
        latest = {**verified, "id": "latest", "finished_at": "2026-11-21T10:02:00+00:00",
                  "outcome": {"readiness": "verified", "browser": "failed"}}
        attach_local_replay(rows, [latest, verified])
        self.assertEqual(rows[0]["local_replay"]["status"], "unverified")
        self.assertEqual(rows[0]["local_replay"]["run_id"], "latest")
        self.assertEqual(rows[0]["action"], "checks_passed")

    def test_review_routing_uses_github_merge_state(self):
        pr = {"reviewDecision": "", "mergeStateStatus": "CLEAN", "mergeable": "MERGEABLE"}
        record = {"draft": False, "action": "checks_passed"}
        cases = [
            ({}, {}, [], "await_maintainer_merge"),
            ({"reviewDecision": "REVIEW_REQUIRED"}, {}, [], "await_maintainer_review"),
            ({"mergeStateStatus": "BEHIND"}, {}, [], "check_branch_update"),
            ({"mergeable": "CONFLICTING"}, {}, [], "resolve_conflicts"),
            ({"mergeStateStatus": "BLOCKED"}, {}, [], "inspect_merge_gate"),
            ({}, {"action": "await_approval"}, [], "await_approval"),
            ({}, {"draft": True}, [], "complete_draft_requirements"),
            ({"reviewDecision": "CHANGES_REQUESTED"}, {}, [], "inspect_review_feedback"),
            ({}, {}, [{"participant": "human", "outdated": False}], "inspect_review_feedback"),
            ({}, {}, [{"participant": "human", "outdated": True}], "await_maintainer_merge"),
        ]
        for pr_fields, receipt_fields, threads, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(
                    review_action({**record, **receipt_fields}, {**pr, **pr_fields}, threads),
                    expected,
                )

    @patch("delivery.upstream_ci.gh_json")
    def test_reads_inline_threads_and_distinguishes_people_and_bots(self, github):
        self.pr.update(reviewDecision="REVIEW_REQUIRED", mergeStateStatus="BLOCKED", mergeable="MERGEABLE")
        human = {"author": {"login": "maintainer", "__typename": "User"},
                 "authorAssociation": "MEMBER", "url": URL + "#human"}
        bot = {"author": {"login": "reviewbot", "__typename": "Bot"},
               "authorAssociation": "CONTRIBUTOR", "url": URL + "#bot"}
        discussion = {**human, "url": URL + "#comment", "isMinimized": False}
        formal = {**bot, "state": "COMMENTED", "commit": {"oid": HEAD}}
        thread = {"isResolved": False, "isOutdated": False, "comments": {"nodes": [human]}}

        def page(threads, head=HEAD):
            return {"data": {"repository": {"pullRequest": {
                "headRefOid": head,
                "author": {"login": "author"},
                "latestReviews": {"nodes": [formal], "pageInfo": {"hasNextPage": False}},
                "comments": {"nodes": [discussion]},
                "reviewThreads": {"nodes": threads},
            }}}}

        def entry(id_, minutes, body, **fields):
            return {"id": id_, "html_url": URL + f"#{id_}", "body": body,
                    "created_at": f"2026-11-21T08:{minutes:02d}:00Z",
                    "user": {"login": "maintainer"}, **fields}

        oldest = entry(1, 0, "Original scope")
        newest = entry(2, 4, "Updated scope")
        submitted = entry(3, 1, "Review body", state="CHANGES_REQUESTED",
                          submitted_at="2026-11-21T08:01:00Z", commit_id=HEAD)
        pending = entry(4, 1, "Unsubmitted draft", state="PENDING")
        root = entry(5, 2, "Inline comment", path="fix.py", pull_request_review_id=3)
        reply = entry(6, 3, "Inline reply", in_reply_to_id=5)
        graph_pages = [page([{**thread, "isResolved": True}]), page([thread])]
        feeds = [[[oldest], [newest]], [[pending], [submitted]], [[root], [reply]]]
        github.side_effect = [self.pr, [{"workflow_runs": []}], graph_pages, *feeds, self.pr]
        record, = inspect_prs([URL], discussion=True)
        self.assertEqual(record["action"], "checks_passed")
        data = record["review"]
        self.assertEqual(data["action"], "inspect_review_feedback")
        self.assertEqual(data["reviews"][0]["participant"], "bot")
        self.assertEqual([t["url"] for t in data["unresolved_threads"]], [human["url"]])
        self.assertEqual([t["resolved"] for t in data["threads"]], [True, False])
        self.assertEqual([t["url"] for t in data["recent_affiliated_comments"]], [discussion["url"]])
        self.assertEqual(data["discussion"]["counts"], {"conversation": 2, "review": 1, "inline": 2})
        entries = data["discussion"]["entries"]
        self.assertEqual([item["body"] for item in entries],
                         ["Original scope", "Review body", "Inline comment", "Inline reply", "Updated scope"])
        self.assertEqual(entries[3]["in_reply_to_id"], 5)
        self.assertEqual(entries[2]["review_id"], 3)
        for call in github.call_args_list[3:6]:
            self.assertIn("--paginate", call.args)
            self.assertIn("--slurp", call.args)

        github.side_effect = [self.pr, [{"workflow_runs": []}], [page([], "c" * 40)]]
        record, = inspect_prs([URL], discussion=True)
        self.assertEqual(record["action"], "checks_passed")
        self.assertEqual(record["review"]["action"], "lookup_failed")

        for discussion_result in ([*feeds, {**self.pr, "updatedAt": "2026-11-21T09:01:00Z"}],
                                  [feeds[0], OSError("missing review page")]):
            github.side_effect = [self.pr, [{"workflow_runs": []}], graph_pages, *discussion_result]
            record, = inspect_prs([URL], discussion=True)
            self.assertEqual(record["review"]["action"], "lookup_failed")
            self.assertNotIn("discussion", record["review"])
