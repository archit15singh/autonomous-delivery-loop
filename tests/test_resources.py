import json
import os
import time
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from delivery import campaign, resources
from delivery.pace.lane import take
from tests import test_campaign


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(resources, "owner_guard"))
        self.disk = self.enterContext(patch.object(resources, "disk_usage")).return_value
        self.disk.free = 30 << 30
        self.level = self.enterContext(patch.object(resources, "pressure", return_value=1))
        self.report = dict(status="running", pace_age_seconds=5)

    def test_serial_build_and_queued_worker(self):
        jobs = self.state / "pace/jobs"
        jobs.mkdir(parents=True)
        packet = jobs / "patch.ready"
        packet.write_text(json.dumps(dict(claim="one", args=["worker"])))
        with resources.heavy(self.state, "build"):
            with self.assertRaisesRegex(ValueError, "busy"):
                with resources.heavy(self.state, "worker"):
                    self.fail()
            self.assertIsNone(take(jobs, "one"))
            self.assertTrue(packet.exists())
            self.assertTrue(campaign.health(self.state, self.report)["heavy"])
        self.assertEqual(take(jobs, "one").suffix, ".running")
        self.assertIn("reconcile_jobs", campaign.health(self.state, self.report)["problems"])

    def test_critical_pressure_stops_child_and_blocks_blind_retry(self):
        self.level.side_effect = [1, 4, 1]
        cmd = [sys.executable, "-c", "import time; time.sleep(5); open('late', 'w').close()"]
        with self.assertRaisesRegex(ValueError, "pressure 4"):
            resources.run(self.state, cmd, self.state)
        self.assertFalse((self.state / "late").exists())
        self.assertIn("interrupted_build", campaign.health(self.state, self.report)["problems"])
        with self.assertRaisesRegex(ValueError, "Reconcile"):
            resources.run(self.state, cmd, self.state)

    def test_disk_and_warning(self):
        self.level.return_value = 2
        with self.assertRaises(ValueError):
            resources.check(self.state, starting=True)
        resources.check(self.state)
        self.disk.free = 14 << 30
        with self.assertRaises(ValueError):
            resources.check(self.state)

    def test_reporter_age_and_real_lock_ownership(self):
        root = self.state / "pace"
        root.mkdir()
        def problems(**changes):
            return campaign.health(self.state, self.report | changes)["problems"]
        with campaign.lock(root / "lane.lock"), campaign.lock(root / "report.lock"):
            self.assertFalse(problems())
            self.assertEqual(problems(pace_age_seconds=61), ["check_reporter"])
            self.assertEqual(problems(status="paused"), ["verify_shutdown"])
        self.assertIn("missing_worker", problems())
        self.assertIn("reconcile_receipts", problems(unfinished=["write"]))
        self.assertFalse(problems(status="paused"))


class BuildCommandTests(unittest.TestCase):
    def test_terminating_guard_stops_build(self):
        fixture = test_campaign.CampaignTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.claim("start")
        root = fixture.state
        child = "import os,time,pathlib; pathlib.Path('pid').write_text(str(os.getpid())); time.sleep(15)"
        cmd = [sys.executable, "-B", "-m", "delivery.resources", "--cwd", str(root),
               "--", sys.executable, "-c", child]
        with subprocess.Popen(cmd, cwd=root, env=fixture.env) as proc:
            try:
                for _ in range(100):
                    if (root / "pid").exists() and (root / "pid").stat().st_size:
                        break
                    time.sleep(.03)
                pid = int((root / "pid").read_text())
            finally:
                proc.terminate()
                proc.wait(timeout=6)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertEqual(json.loads((root / "heavy.json").read_text())["status"], "interrupted")

    def test_pause_claim_limits_and_recovery(self):
        fixture = test_campaign.CampaignTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root = fixture.state
        cmd = [sys.executable, "-B", "-m", "delivery.resources"]
        def call(*args):
            return subprocess.run([*cmd, *args], cwd=root, env=fixture.env, capture_output=True, text=True)
        build = ["--cwd", str(root), "--", sys.executable, "-c",
                 "import os; assert 'ADL_RUN_ID' not in os.environ; assert os.getenv('GOMAXPROCS')=='2'"]
        self.assertNotEqual(call(*build).returncode, 0)
        fixture.claim("start")
        (root / "heavy.json").write_text('{"status":"running"}')
        self.assertIn("interrupted_build", fixture.call("status")["health"]["problems"])
        self.assertEqual(call("--reviewed", "No surviving process, partial logs kept").returncode, 0)
        result = call(*build)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((root / "heavy.json").read_text())["exit_code"], 0)
        fixture.call("pause")
        self.assertNotEqual(call(*build).returncode, 0)
