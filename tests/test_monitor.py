import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
PR = "https://github.com/example/repo/pull/1"


class MonitorContractTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.state = Path(workspace.name)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("DELIVERY_")}
        self.env.update(DELIVERY_PYTHON=sys.executable, PATH=f"{self.state}:{os.environ['PATH']}",
                        MONITOR_FIXTURE=str(self.state))
        self.write("merge-only-roster.txt", PR + "\n")
        self.write("ranked-targets-20261122.tsv", "repository\n")
        self.write("merged-learning.json", {"repositories": []})
        self.write("engagement-holds.json", [])
        self.write("focus.json", {"review_at": "2099-01-01T00:00:00Z",
                                  "repositories": [{"repository": "example/repo"}]})
        self.write("queue.json", {"pull_requests": [{"url": PR, "state": "MERGED"}]})
        self.command("gh", """import json, os, sys
from pathlib import Path
state = Path(os.environ["MONITOR_FIXTURE"])
with (state / "calls").open("a") as log:
    log.write(json.dumps(sys.argv[1:]) + chr(10))
if sys.argv[1:3] == ["pr", "view"] and sys.argv[3] == "1":
    print(json.dumps({"state": "MERGED", "headRefOid": "a"*40, "baseRefOid": "b"*40,
                      "isDraft": False, "baseRefName": "main", "closingIssuesReferences": [],
                      "mergeCommit": {"oid": "c"*40}, "mergedBy": None,
                      "mergedAt": "2026-11-21T12:00:00Z"}))
elif sys.argv[1:3] == ["api", "graphql"]:
    print(json.dumps({"data": {"r0": {"stargazerCount": 20}}}))
elif sys.argv[1:5] == ["api", "-X", "GET", "search/issues"]:
    print(json.dumps({"items": [], "total_count": 0, "incomplete_results": False}))
else:
    sys.stderr.write("HTTP 429 rate limit exceeded")
    sys.exit(1)
""")
        self.command("sleep", "import sys; assert sys.argv[1:] == ['30']")

    def write(self, name, content):
        (self.state / name).write_text(content if isinstance(content, str) else json.dumps(content))

    def command(self, name, script):
        self.write(name, f"#!{sys.executable}\n{script}\n")
        (self.state / name).chmod(0o700)

    def read(self, name):
        return json.loads((self.state / name).read_text())

    def monitor(self, **env):
        return subprocess.run(["sh", "scripts/monitor-upstream-queue.sh", str(self.state)],
                              cwd=ROOT, env={**self.env, **env}, capture_output=True, text=True, timeout=30)

    def test_read_only_default_reuses_terminal_evidence_and_preserves_board_on_partial_scan(self):
        first = self.monitor()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.read("queue-scan-health.json")["board"], "fresh")
        events = self.read("upstream-events.json")
        self.assertTrue(events)
        self.assertTrue(all("result" not in receipt for receipt in events.values()))
        self.assertFalse((self.state / "autonomous-loop-receipts.json").exists())

        second = self.monitor()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.read("queue-scan-health.json")["cached_merges"], 1)
        calls = (self.state / "calls").read_text().splitlines()
        self.assertEqual(sum(json.loads(call)[:2] == ["pr", "view"] for call in calls), 1)

        previous = self.read("queue-live-board.json")
        self.write("merge-only-roster.txt", f"{PR}\n{PR[:-1]}2\n")
        failed = self.monitor()
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(self.read("queue-live-board.json"), previous)
        health = self.read("queue-scan-health.json")
        self.assertEqual((health["board"], health["phase"], health["attempts"]),
                         ("stale", "github_rate_limit", 2))

    def test_explicit_dispatch_modes_are_mutually_exclusive_and_record_results(self):
        runner = str(self.state / "runner")
        self.command("runner", "print('{\"outcome\":\"verified\",\"evidence\":\"fixture\"}')")
        denied = self.monitor(DELIVERY_EVENT_RUNNER=runner, DELIVERY_LOOP_POLICY="policy.json")
        self.assertEqual(denied.returncode, 2)
        self.assertFalse((self.state / "calls").exists())

        external = self.monitor(DELIVERY_EVENT_RUNNER=runner)
        self.assertEqual(external.returncode, 0, external.stderr)
        records = self.read("upstream-events.json")
        self.assertTrue(any(row.get("result", {}).get("outcome") == "verified" for row in records.values()))
        self.assertFalse((self.state / "autonomous-loop-receipts.json").exists())

        subject = "proposal:fixture:one"
        self.write("proposals.json", {subject: {"id": subject, "repository": "example/repo",
                                               "state": "candidate", "history": [{"at": "first"}]}})
        self.write("autonomous-loop-policy.json", {"jobs": {subject: {"qualify": {"argv": [
            sys.executable, "-c", "print('{\"outcome\":\"no_candidate\",\"head\":null,\"evidence\":\"fixture\"}')"
        ]}}}})
        configured = self.monitor()
        self.assertEqual(configured.returncode, 0, configured.stderr)
        (receipt,) = self.read("autonomous-loop-receipts.json").values()
        self.assertEqual(receipt["result"]["outcome"], "no_candidate")

    def test_campaign_monitor_writes_merge_paths_after_refresh(self):
        self.write("focus.json", {"author": "example", "started_at": "2026-11-21T00:00:00Z",
                                  "review_at": "2099-01-01T00:00:00Z",
                                  "repositories": [{"repository": "example/repo"}]})
        result = self.monitor()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.read("merge-paths.json")
        self.assertEqual(report["queue_observed_at"], self.read("queue.json")["observed_at"])
        self.assertEqual((report["targets"], report["errors"], report["discovery_error"]), (0, [], None))
