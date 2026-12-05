from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from delivery.upstream import run_check


class ReplayProcesses(unittest.TestCase):
    def test_replay_stops_background_writer_before_finalizing_log(self):
        child = "import time; time.sleep(0.8); print('late output', flush=True)"
        for delay, exit_code in ((10, None), (0, 0)):
            with self.subTest(delay=delay), TemporaryDirectory() as root:
                folder = Path(root)
                log = folder / "replay.log"
                script = (
                    "import subprocess, sys, time; "
                    f"subprocess.Popen([sys.executable, '-c', {child!r}]); "
                    f"print('started', flush=True); time.sleep({delay})"
                )
                receipt = run_check(folder, [sys.executable, "-c", script], 0.4,
                                    {"exit": 0, "contains": "started"}, log)
                self.assertEqual(receipt["exit"], exit_code)
                self.assertEqual(receipt["passed"], delay == 0)
                time.sleep(0.9)
                self.assertNotIn(b"late output", log.read_bytes())
                self.assertEqual(receipt["log_sha256"], sha256(log.read_bytes()).hexdigest())
