import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from delivery.upstream_loop import cycle, execute, plan, publish_branch, run_recipe
from delivery.upstream_next import read, write


class AutonomousLoopTests(unittest.TestCase):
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
