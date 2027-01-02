import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from delivery.campaign import lock
from delivery.upstream_next import write
from tests import test_campaign, test_upstream_brief


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.campaign = test_campaign.CampaignTests()
        self.campaign.setUp()
        self.addCleanup(self.campaign.doCleanups)
        self.root = self.campaign.state
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "calc.py").write_text("def add(a, b): return a - b\n")
        self.git("add", "calc.py")
        self.git("-c", "user.name=ADL", "-c", "user.email=adl@example.org",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        case = self.campaign.case
        case.focus["repositories"].append({"repository": "team/other"})
        case.row["head"] = case.path["head"] = self.base
        case.save()
        # The fixture bound the original one-repository scope before setup.
        (self.root / ".adl/active-campaign").unlink()
        (self.root / "campaign.json").unlink()
        self.campaign.call("bind", self.root)
        self.campaign.claim("start")
        self.env = self.campaign.env
        self.env.update(GITHUB_ACTIONS="false", PATH=f"{self.root}:{os.environ['PATH']}")
        self.fake = self.root / "codex"
        self.fake.write_text("""#!/usr/bin/env python3
import os, sys, json, pathlib
args = sys.argv
assert 'ADL_RUN_ID' not in os.environ
assert args[args.index('--model')+1] == 'gpt-6.2-sol'
assert 'model_reasoning_effort="medium"' in args
assert args[args.index('--sandbox')+1] == 'workspace-write'
assert 'network_access=true' not in ' '.join(args)
print(json.dumps(dict(type='thread.started',thread_id='fake')))
print(json.dumps(dict(type='turn.started')))
print(json.dumps(dict(type='turn.completed',usage=dict(input_tokens=100,cached_input_tokens=20,output_tokens=7))))
pathlib.Path('calc.py').write_text('def add(a, b): return a + b\\n')
""")
        self.fake.chmod(0o700)
        self.out = self.root / "candidate.patch"
        self.cmd = [sys.executable, "-B", "-m", "delivery.adl_codex", "worker",
                    "--primary", "team/other", "--item", test_upstream_brief.PR,
                    "--repo", str(self.repo), "--base", self.base, "--allow", "calc.py",
                    "--output", str(self.out)]

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def invoke(self, *extra, fail=False):
        r = subprocess.run(self.cmd + list(extra), cwd=self.root, env=self.env,
                           capture_output=True, input="Fix add", text=True, timeout=20)
        self.assertEqual(r.returncode, 2 if fail else 0, r.stderr)
        return r.stderr

    def test_stage_and_run_revision_bound_patch(self):
        from delivery.pace.lane import take

        jobs = self.root / "pace/jobs"
        jobs.mkdir(parents=True)
        command = [*self.cmd[:3], "delivery.pace.flow", "patch", *self.cmd[5:-2]]
        result = subprocess.run(command, input="Fix add", cwd=self.root, env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        control = json.loads((self.root / "campaign.json").read_text())
        task = json.loads(take(jobs, control["claimed_at"]).read_text())
        self.assertIn("--version", task["args"])
        self.assertIn("evidence changed", self.invoke("--version", "stale", fail=True))
        self.cmd = self.cmd[:4] + task["args"]
        self.invoke()
        self.assertIn("a + b", Path(json.loads(result.stdout)["output"]).read_text())
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_patch_isolated_and_counted(self):
        self.env["ADL_PACE_JOB"] = "fixture-patch"
        self.invoke()
        self.assertIn("a + b", self.out.read_text())
        self.assertEqual(self.git("status", "--porcelain"), "")
        usage = json.loads(next((self.root / "codex-usage").glob("*.json")).read_text())
        self.assertTrue(usage["complete"])
        self.assertEqual(usage["pace_job"], "fixture-patch")
        self.assertEqual(usage["observed"]["input_tokens"], 100)

    def test_owner_scope_head_and_exclusion(self):
        with lock(self.root / ".codex-worker.lock"):
            self.assertIn("busy", self.invoke(fail=True))
        self.assertIn("different", self.invoke("--primary", "team/repo", fail=True))
        self.assertIn("revision", self.invoke("--base", "b"*40, fail=True))
        write(self.root / "engagement-holds.json", [{"repository": "team/repo", "state": "do_not_engage"}])
        self.assertIn("eligible", self.invoke(fail=True))
        self.campaign.call("pause")
        self.assertIn("ownership", self.invoke(fail=True))
        self.assertFalse(self.out.exists())

    def test_protected_change_never_leaves_checkout(self):
        with self.fake.open("a") as f:
            f.write("pathlib.Path('unlisted').write_text('unexpected')\n")
        self.assertIn("protected paths", self.invoke(fail=True))
        self.assertFalse(self.out.exists())
        self.assertFalse((self.repo / "unlisted").exists())

    def test_discard_result_on_revocation_and_retain_usage(self):
        with self.fake.open("a") as f:
            f.write(f"pathlib.Path({str(self.root / 'campaign.json')!r}).write_text('{{}}')\n")
        self.assertIn("ownership", self.invoke(fail=True))
        self.assertFalse(self.out.exists())
        self.assertEqual(len(list((self.root / "codex-usage").glob("*.json"))), 1)

    def test_worker_honors_policy_without_portfolio(self):
        note = dict(source="https://example.org/rules", checked_at="2027-01-01",
                    requirements={"code": "human_required"})
        (self.root / "coverage.json").write_text(json.dumps({"team/repo": dict(contribution_policy=note)}))
        self.assertIn("publication gate", self.invoke(fail=True))
        self.assertFalse(self.out.exists())
