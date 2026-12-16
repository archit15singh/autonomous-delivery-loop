from pathlib import Path
import subprocess
import sys
import unittest


class BriefDemoTests(unittest.TestCase):
    def test_readme_example_matches_offline_replay(self):
        root = Path(__file__).resolve().parents[1]
        output = subprocess.check_output([sys.executable, root / "scripts/demo-brief.py"], text=True)
        self.assertIn("```text\n" + output + "```", (root / "README.md").read_text())
