import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from delivery.upstream_loop import cycle, execute, inspect, plan, publish_branch, route, run_recipe
from delivery.upstream_next import pr_evidence, project, read, write


class AutonomousLoopTests(unittest.TestCase):
    def test_terminal_proposals_stay_monitored_with_legacy_owners(self):
        for state in ("published", "dropped"):
            item = {"id": "proposal:test", "kind": "proposal", "repository": "example/repo",
                    "state": state, "owner": "contributor", "next": "Archive"}
            action = route(item, {}, {}, {})
            self.assertEqual((action["owner"], action["action"]), ("monitor", "monitor"))


    @patch("delivery.upstream_loop.run_recipe")
    @patch("delivery.upstream_loop.issue_coverage")
    def test_linked_issue_is_rechecked_before_publication(self, coverage, recipe):
        issue = "https://github.com/example/repo/issues/42"
        competing = "https://github.com/example/repo/pull/43"
        candidate = "a" * 40
        proposal = {"id": "proposal:example:42", "kind": "proposal", "repository": "example/repo",
                    "issue": issue, "owner": "contributor", "state": "qualified",
                    "next": "Verify the fix.", "history": [{"at": "now"}]}
        policy = {"authorized_writes": ["publish"],
                  "jobs": {proposal["id"]: {stage: {"argv": ["/job"]}
                                            for stage in ("qualify", "repair", "verify_candidate", "publish")}}}
        coverage.side_effect = [
            {"route": "eligible", "reason": "no_recorded_fix"},
            {"route": "eligible", "reason": "no_recorded_fix"},
            {"route": "eligible", "reason": "no_recorded_fix"},
            {"route": "skip", "reason": "existing_open_pr", "related_prs": [competing]},
        ]
        recipe.side_effect = [
            {"outcome": "qualified"},
            {"outcome": "candidate", "candidate": candidate},
            {"outcome": "verified", "candidate": candidate},
        ]
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            write(state / "next-steps.json", {"items": [proposal]})
            for stage in ("qualify", "repair", "verify_candidate"):
                self.assertEqual(cycle(state, policy, apply=True)["selected"]["action"], stage)
            result = cycle(state, policy, apply=True)
            self.assertEqual(result["selected"]["action"], "publish")
            self.assertEqual(result["result"]["outcome"], "blocked")
            self.assertEqual(result["result"]["evidence"], [competing])
            self.assertIsNone(cycle(state, policy, apply=True)["selected"])
        self.assertEqual(recipe.call_count, 3)
        self.assertEqual(coverage.call_count, 4)

    def test_verified_candidate_requires_authorization_before_publication(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            proposal = {"id": "proposal:example:1", "kind": "proposal", "repository": "example/repo",
                        "owner": "contributor", "state": "qualified", "next": "Verify the fix.",
                        "history": [{"at": "now"}]}
            write(state / "next-steps.json", {"items": [proposal]})
            outcomes = {"qualify": "qualified", "repair": "candidate",
                        "verify_candidate": "verified", "publish": "published"}
            candidate = "a" * 40
            jobs = {
                action: {"argv": [sys.executable, "-c",
                                  "import json,sys; a=json.load(sys.stdin); "
                                  f"print(json.dumps(dict(outcome={outcome!r}, evidence='fixture', "
                                  f"head=a['head'], candidate={candidate!r}, "
                                  "url='https://github.com/example/repo/pull/2')))"]}
                for action, outcome in outcomes.items()
            }
            policy = {"jobs": {proposal["id"]: jobs}}
            for action in ("qualify", "repair", "verify_candidate"):
                self.assertEqual(cycle(state, policy, apply=True)["selected"]["action"], action)
            self.assertIsNone(cycle(state, policy, apply=True)["selected"])
            with patch("delivery.upstream_loop.gh_json", return_value={
                "headRefOid": candidate, "state": "OPEN",
            }):
                policy["authorized_writes"] = ["publish"]
                self.assertEqual(cycle(state, policy, apply=True)["result"]["outcome"], "published")
            self.assertIsNone(cycle(state, policy, apply=True)["selected"])
            self.assertEqual(len(read(state / "autonomous-loop-receipts.json", {})), 4)
            roster = subprocess.check_output(
                [sys.executable, "-m", "delivery.upstream_next", str(state), "published"], text=True
            )
            self.assertEqual(roster.strip(), "https://github.com/example/repo/pull/2")


    def test_failed_ci_outranks_outreach_and_holds_prevent_execution(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            write(state / "engagement-holds.json", [{"state": "do_not_engage", "organization": "held"}])
            failure = {"id": "https://github.com/example/repo/pull/1", "kind": "pull_request",
                       "repository": "example/repo", "head": "a" * 40, "evidence": "checks",
                       "state": "ci_failed", "signal": "investigate_failure",
                       "owner": "contributor", "next": "Inspect CI."}
            held = {**failure, "id": "https://github.com/held/repo/pull/2", "repository": "held/repo"}
            actions = plan(state, {}, {"items": [held, failure]}, {})
            self.assertEqual([(a["action"], a["owner"]) for a in actions],
                             [("analyze_ci", "loop"), ("monitor", "monitor")])

    def test_dco_signoff_is_monitored_for_the_author(self):
        url = "https://github.com/example/repo/pull/1"
        row = {"url": url, "repository": "example/repo", "head": "a" * 40,
               "tier": "active", "ci_action": "await_author_signoff"}
        report = project({"pull_requests": [row]}, {}, {}, "now")
        [item] = report["items"]
        self.assertEqual((item["state"], item["owner"], item["runnable"]), ("author_signoff", "user", False))
        with tempfile.TemporaryDirectory() as root:
            [action] = plan(Path(root), {}, report, {})
        self.assertEqual((action["action"], action["owner"]), ("monitor", "user"))

    def test_receipt_outcomes_only_advance_the_matching_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            url = "https://github.com/example/repo/pull/1"
            item = {"id": url, "kind": "pull_request", "repository": "example/repo",
                    "state": "ci_failed", "owner": "contributor", "head": "a" * 40,
                    "base": "b" * 40, "evidence": "checks", "signal": "investigate_failure",
                    "next": "Inspect CI."}
            report = {"items": [item]}
            initial = plan(state, {}, report, {})[0]
            history = {initial["key"]: {"decision": initial, "result": {"outcome": "analyzed"}}}
            self.assertEqual(plan(state, {}, report, history)[0]["action"], "configure_job")

            for field in ("head", "base", "evidence"):
                with self.subTest(field=field):
                    changed = {"items": [{**item, field: "c" * 40}]}
                    self.assertEqual(plan(state, {}, changed, history)[0]["action"], "analyze_ci")

    def test_local_timeout_is_visible_after_restart_and_needs_operator(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            item = {"id": "https://github.com/example/repo/pull/1", "kind": "pull_request",
                    "repository": "example/repo", "state": "review_feedback", "owner": "contributor",
                    "head": "a" * 40, "evidence": "review", "signal": "inspect_review_feedback",
                    "next": "Inspect review."}
            report = {"items": [item]}
            write(state / "next-steps.json", report)
            policy = {"jobs": {item["id"]: {"verify": {"argv": ["/verify"]}}}}
            with patch("delivery.upstream_loop.execute",
                       side_effect=subprocess.TimeoutExpired(["/verify"], 1)) as execute_job:
                with self.assertRaises(subprocess.TimeoutExpired):
                    cycle(state, policy, apply=True)
                history = read(state / "autonomous-loop-receipts.json", {})
                receipt = next(iter(history.values()))
                self.assertEqual(receipt["result"]["outcome"], "interrupted")
                self.assertIsNone(cycle(state, policy, apply=True)["selected"])
                execute_job.assert_called_once()
            for legacy in (False, True):
                if legacy:
                    receipt.pop("result")
                blocked = plan(state, policy, report, history)[0]
                self.assertEqual((blocked["action"], blocked["owner"]), ("verify", "operator"))
                self.assertIn("Review the attempt", blocked["reason"])
            changed = {"items": [{**item, "head": "b" * 40}]}
            self.assertEqual(plan(state, policy, changed, history)[0]["owner"], "loop")

    @patch("delivery.upstream_loop.inspect_pr")
    def test_live_gate_revalidation_preserves_discussion_overlay(self, inspect_pr):
        url = "https://github.com/example/repo/pull/1"
        head, base = "a" * 40, "b" * 40
        review_gate = "await_maintainer_review"
        discussion = [{"url": url + "#comment"}]
        checks = [{"name": "Tests", "state": "success"}, {"name": "Lint", "state": "success"}]
        live = {"state": "OPEN", "draft": False, "head": head, "base": base,
                "action": "wait_for_ci", "signals": checks,
                "review": {"action": review_gate, "base_tip": base,
                           "recent_affiliated_comments": discussion}}
        row = {**live, "url": url, "repository": "example/repo", "tier": "active",
               "checks": checks[::-1], "ci_action": live["action"]}
        previous = {"items": [{"id": url, "comments": []}]}
        item = project({"pull_requests": [row]}, {}, previous, "now")["items"][0]
        self.assertEqual(item["signal"], "inspect_discussion")
        self.assertEqual(item["evidence"], pr_evidence({**row, "checks": checks}))
        inspect_pr.return_value = live
        with tempfile.TemporaryDirectory() as root:
            action = plan(Path(root), {"jobs": {url: {"verify": {"argv": ["/verify"]}}}},
                          {"items": [item]}, {})[0]
        self.assertEqual(inspect(action), live)
        live["review"]["action"] = "inspect_review_feedback"
        with self.assertRaisesRegex(ValueError, "live PR gate changed"):
            inspect(action)

    def test_incomplete_write_blocks_a_new_head_for_the_same_subject(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            repo = "example/repo"
            url = f"https://github.com/{repo}/pull/1"
            item = {"id": url, "kind": "pull_request", "repository": repo, "state": "merge_pending",
                    "owner": "maintainer", "head": "a" * 40, "signal": "await_maintainer_merge",
                    "evidence": "approved", "next": "Monitor the merge decision."}
            policy = {"merge_repositories": {repo: "merge"}, "authorized_writes": ["merge"]}
            initial = plan(state, policy, {"items": [item]}, {})[0]
            history = {initial["key"]: {"decision": initial}}
            changed = {"items": [{**item, "head": "b" * 40, "evidence": "approved again"},
                                 {**item, "id": f"https://github.com/{repo}/pull/2"}]}

            for outcome in (None, "interrupted", "uncertain"):
                with self.subTest(outcome=outcome):
                    if outcome:
                        history[initial["key"]]["result"] = {"outcome": outcome}
                    runnable, blocked = plan(state, policy, changed, history)
                    self.assertEqual((runnable["id"], runnable["action"], runnable["owner"]),
                                     (changed["items"][1]["id"], "merge", "loop"))
                    self.assertEqual((blocked["id"], blocked["action"], blocked["owner"]),
                                     (url, "merge", "operator"))
                    self.assertEqual(blocked["reason"], "Reconcile the previous write attempt with GitHub.")

    @patch("delivery.upstream_loop.subprocess.run")
    @patch("delivery.upstream_loop.gh_json")
    @patch("delivery.upstream_loop.inspect")
    def test_merge_uses_exact_head_and_verifies_remote_commit(self, inspect, github, run):
        url = "https://github.com/example/repo/pull/1"
        head = "a" * 40
        merge = "b" * 40
        inspect.return_value = {"review": {"action": "await_maintainer_merge", "merge_state": "CLEAN"}}
        github.side_effect = [{"viewerPermission": "ADMIN"},
                              {"state": "MERGED", "mergeCommit": {"oid": merge}}]
        result = execute(None, {"action": "merge", "id": url, "head": head, "repository": "example/repo"},
                         {"merge_repositories": {"example/repo": "squash"}})
        self.assertEqual(result, {"outcome": "merged", "evidence": merge})
        self.assertEqual(run.call_args.args[0],
                         ["gh", "pr", "merge", url, "--squash", "--match-head-commit", head])

    @patch("delivery.upstream_loop.inspect")
    def test_ci_license_failure_is_an_author_gate(self, inspect):
        inspect.return_value = {"signals": [{"name": "CLA gate", "state": "failure"}]}
        result = execute(None, {"action": "analyze_ci", "head": "a" * 40}, {})
        self.assertEqual(result["outcome"], "external_gate")

    @patch("delivery.upstream_loop.gh_json")
    @patch("delivery.upstream_loop.subprocess.run")
    def test_publish_rejects_a_shifted_base_before_push(self, run, github):
        github.return_value = {"sha": "c" * 40}
        action = {"repository": "example/repo", "candidate": "a" * 40,
                  "recipe": {"publish": {"head_repository": "example/repo",
                                        "base_branch": "main", "base": "b" * 40,
                                        "branch": "fix", "cwd": "/tmp"}}}
        with self.assertRaisesRegex(ValueError, "base moved"):
            publish_branch(action)
        self.assertEqual([call.args[0][1] for call in run.call_args_list],
                         ["check-ref-format", "merge-base"])

    @patch("delivery.upstream_loop.subprocess.run")
    def test_lima_runs_only_the_configured_command(self, run):
        run.return_value.stdout = json.dumps({"outcome": "reproduced", "head": "head", "evidence": "receipt"})
        action = {"action": "verify", "head": "head", "recipe": {
            "verify": {"environment": "lima", "instance": "delivery", "limactl": "/bin/limactl",
                       "argv": ["/verify", "--fixture"]},
        }}
        self.assertEqual(run_recipe(action, 90)["outcome"], "reproduced")
        self.assertEqual(run.call_args.args[0],
                         ["/bin/limactl", "shell", "delivery", "--", "/verify", "--fixture"])
        self.assertEqual(run.call_args.kwargs["timeout"], 90)


if __name__ == "__main__":
    unittest.main()
