from contextlib import chdir, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from delivery import runtime_cli, work_intake
from delivery.__main__ import main


class CliRoutingTests(unittest.TestCase):
    def test_pilot_exit_status_uses_the_requested_operation(self):
        receipt = {"verdict": "failed", "cleanup": {"status": "confirmed"}}
        cases = [
            ("compose-pilot", "compose_pilot", ["--socket", "docker.sock"]),
            ("lima-pilot", "lima_pilot", []),
            ("kube-pilot", "kube_pilot", ["--context", "kind-adl-test", "--kubeconfig", "config"]),
        ]
        for command, driver, options in cases:
            for flags, expected in (([], 1), (["--cleanup-only"], 0)):
                argv = ["delivery", "factory", command, "--state", "state", *options, *flags]
                with self.subTest(command=command, flags=flags), patch("sys.argv", argv), \
                        patch.object(runtime_cli, driver, return_value=receipt) as operation, \
                        redirect_stdout(StringIO()) as output:
                    self.assertEqual(main(), expected)
                    self.assertEqual(json.loads(output.getvalue()), receipt)
                    self.assertEqual(operation.call_args.kwargs["cleanup_only"], bool(flags))

    def test_linked_worktree_intake_obeys_operator_org_hold_before_github(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            main_checkout, linked = root / "main", root / "linked"
            subprocess.run(["git", "init", "-q", str(main_checkout)], check=True)
            subprocess.run(["git", "-C", str(main_checkout), "-c", "user.name=Tester",
                            "-c", "user.email=test@example.test", "commit", "-qm", "base", "--allow-empty"],
                           check=True)
            subprocess.run(["git", "-C", str(main_checkout), "worktree", "add", "--quiet",
                            "--detach", str(linked), "HEAD"], check=True)
            registry = main_checkout / ".adl" / "upstream-ci" / "engagement-holds.json"
            registry.parent.mkdir(parents=True)
            source = "https://github.com/example/project/pull/1"
            registry.write_text(json.dumps([{"organization": "example", "scope": "organization",
                                             "state": "do_not_engage", "source": source}]))
            blocked = "https://github.com/Example/another/issues/42"
            independent = "https://github.com/example-other/project/issues/42"
            item = {"state": "OPEN", "policy_checked": True, "scope_agreed": True, "reproduction": "observed",
                    "acceptance": {"expected": "verified", "control": "verified", "boundary": "verified"},
                    "impact": 5, "repository_fit": 100, "effort": 1}
            facts, candidates = root / "facts.json", root / "candidates.json"
            facts.write_text(json.dumps(item))
            candidates.write_text(json.dumps([{**item, "issue": blocked}, {**item, "issue": independent}]))
            with chdir(linked), patch("delivery.work_intake.gh_json") as api:
                for arguments in (["intake", str(facts), "--github-issue", blocked],
                                  ["rank-issues", str(candidates)]):
                    with patch("sys.argv", ["delivery", "factory", *arguments]), redirect_stdout(StringIO()) as out:
                        self.assertEqual(main(), 0)
                    result = json.loads(out.getvalue())
                    if arguments[0] == "rank-issues":
                        self.assertEqual(result["next_issue"], independent)
                        result = result["waiting_or_skipped"][0]
                    self.assertEqual(result["reason"], "upstream_engagement_blocked")
                    self.assertEqual(result["evidence"], source)
                api.assert_not_called()

            # A campaign can be bound in a linked checkout while the operator
            # runs intake in another worktree.
            local = linked / ".adl"
            state = local / "upstream-ci" / "active"
            state.mkdir(parents=True)
            (local / "active-campaign").write_text(json.dumps(str(state)))
            repo_url = "https://github.com/other/project"
            hold = {"scope": "repository", "repository": "other/project",
                    "state": "do_not_engage", "source": repo_url}
            (state / "engagement-holds.json").write_text(json.dumps([hold]))
            with chdir(main_checkout):
                holds = work_intake.load_engagement_holds()
                self.assertEqual(holds, {"example": source, "other/project": repo_url})
                self.assertTrue(work_intake.engagement_hold(repo_url + "/issues/1", holds))
                self.assertIsNone(work_intake.engagement_hold("https://github.com/other/lib/issues/1", holds))

    def test_live_trust_report_refreshes_contributions_and_dependencies_and_reports_stale_facts(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tracked, facts = root / "tracked.json", root / "facts.json"
            pr, fix = "https://github.com/example/repo/pull/1", "https://github.com/example/repo/pull/2"
            tracked.write_text(json.dumps([{"url": pr}]))
            stale = {"pr": pr, "revision": "a" * 40, "kind": "upstream_ci_dependency",
                     "evidence": fix, "summary": "Prior failure", "covered_checks": [pr + "#check"]}
            facts.write_text(json.dumps([stale]))
            changed = {"url": pr, "head": "b" * 40, "state": "OPEN", "action": "investigate_failure"}
            observed_fix = {"url": fix, "state": "OPEN"}
            argv = ["delivery", "factory", "trust-report", str(tracked), "--facts", str(facts), "--refresh"]
            with (
                patch("sys.argv", argv),
                patch("delivery.factory_cli.inspect_prs", side_effect=[[changed], [observed_fix]]) as inspect,
                redirect_stdout(StringIO()) as output,
            ):
                self.assertEqual(main(), 0)
            self.assertEqual([call.args[0] for call in inspect.call_args_list], [[pr], [fix]])
            report = json.loads(output.getvalue())
            self.assertEqual(report["stale_facts"][0]["observed_revision"], "b" * 40)
            self.assertEqual(report["queue"][0]["next"], "diagnose_ci")
            self.assertEqual(report["observations"], {"contributions": [changed], "dependencies": [observed_fix]})

    def test_indexed_replay_rejects_browser_required_case_before_running(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            contract = root / "contract.json"
            contract.write_text(json.dumps({"readiness": {"browser_required": True}}))
            argv = ["delivery", "upstream-replay", "--repo", str(root), "--contract", str(contract),
                    "--output", str(root / "output"), "--runs", str(root / "runs"),
                    "--pr", "https://github.com/example/repo/pull/1"]
            with (
                patch("sys.argv", argv),
                patch("delivery.upstream_cli.running_definition", return_value={"revision": "a" * 40}),
                patch("delivery.upstream_cli.replay") as run,
                redirect_stderr(StringIO()) as error,
                self.assertRaises(SystemExit) as exit_,
            ):
                main()
            self.assertEqual(exit_.exception.code, 2)
            self.assertIn("index browser-required work with upstream-prepare", error.getvalue())
            run.assert_not_called()

    def test_upstream_merges_and_pending_collection_keep_their_distinct_exit_codes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            scan = root / "scan.json"
            scan.write_text("[]")
            report = {"missing_prs": ["unavailable"], "branches": []}
            destination = root / "reports" / "merges.json"
            argv = ["delivery", "upstream-merges", str(scan), "--output", str(destination)]
            with patch("sys.argv", argv), patch("delivery.upstream_cli.merge_precedents", return_value=report):
                self.assertEqual(main(), 1)
            self.assertEqual(json.loads(destination.read_text()), report)

            argv = ["delivery", "factory", "hosted-runtime", "collect", "--state", str(root)]
            with patch("sys.argv", argv), patch.object(runtime_cli.hosted_runtime, "collect",
                                                       return_value={"status": "queued"}), \
                    redirect_stdout(StringIO()) as output:
                self.assertEqual(main(), 3)
                self.assertEqual(json.loads(output.getvalue()), {"status": "queued"})
