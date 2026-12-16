import subprocess
import unittest

from delivery.upstream_events import dispatch
from delivery.upstream_loop import cycle
from tests import test_monitor


class CampaignDispatchTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_monitor.MonitorContractTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.state = self.fixture.state

    def test_managed_state_excludes_both_legacy_executors_without_a_pointer(self):
        self.fixture.write("campaign.json", {"status": "running"})
        with self.assertRaisesRegex(ValueError, "Managed campaign"):
            dispatch(self.state, "no-runner")
        with self.assertRaisesRegex(ValueError, "Managed campaign"):
            cycle(self.state, {}, apply=True)
        self.assertFalse((self.state / "autonomous-loop-plan.json").exists())
        self.assertFalse((self.state / "upstream-events.json").exists())

    def test_inactive_or_corrupt_state_never_scans(self):
        for status in ("paused", "completed", "blocked", "unknown"):
            self.fixture.write("campaign.json", {"status": status})
            result = self.fixture.monitor()
            self.assertEqual(result.returncode, 2 if status == "unknown" else 0, result.stderr)
        self.fixture.write("campaign.json", "{")
        self.assertNotEqual(self.fixture.monitor().returncode, 0)
        self.assertFalse((self.state / "calls").exists())
        self.assertFalse((self.state / "queue-scan-health.json").exists())

    def test_managed_or_explicit_observation_ignores_runner_and_policy(self):
        self.fixture.write("autonomous-loop-policy.json", "invalid policy")
        for status in (None, "running", "waiting"):
            args = ["sh", "scripts/monitor-upstream-queue.sh", str(self.state)]
            if status:
                self.fixture.write("campaign.json", {"status": status})
            else:
                args.append("--observe-only")
            env = dict(self.fixture.env)
            if status != "waiting":
                env.update(DELIVERY_EVENT_RUNNER="no-runner", DELIVERY_LOOP_POLICY="no-policy")
            result = subprocess.run(args, cwd=test_monitor.ROOT, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.fixture.read("queue-scan-health.json")["phase"], "complete")
            events = self.fixture.read("upstream-events.json")
            self.assertTrue(events)
            self.assertFalse(any("result" in event for event in events.values()))
