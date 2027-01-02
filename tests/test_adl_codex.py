import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


class RoutingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.fake = root / "codex"
        self.fake.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
if "exec" in args: args.append(sys.stdin.read())
data = json.dumps([args, os.getenv("ADL_RUN_ID")])
if "exec" in args:
    pathlib.Path(args[args.index("--output-last-message")+1]).write_text(data)
else:
    print(data)
""")
        self.fake.chmod(0o700)
        self.enterContext(patch.dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                                    ADL_RUN_ID="", GITHUB_ACTIONS="false"))

    def route(self, task):
        result = subprocess.run([sys.executable, "-B", "-m", "delivery.adl_codex", task],
                                capture_output=True, text=True, input="Check evidence", check=True)
        args, claim = json.loads(result.stdout)
        self.assertIsNone(claim)
        return args

    def test_fresh_owner(self):
        self.enterContext(patch.dict(os.environ, ADL_RUN_ID="old"))
        for task in ("start", "resume"):
            args = self.route(task)
            self.assertEqual(args[args.index("--model")+1], "gpt-6.2-sol")
            self.assertIn('model_reasoning_effort="medium"', args)
            self.assertIn("model_auto_compact_token_limit=64000", args)
            self.assertTrue(args[-1].startswith(task.title() + " ADL."))
            for path in (".agents/skills/adl/SKILL.md", "prompts/pace.md"):
                self.assertIn(path, args[-1].split())
                self.assertTrue(Path(path).is_file())

    def test_empty_request_or_failed_helper_cannot_give_advice(self):
        self.fake.write_text("#!/bin/sh\nexit 42\n")
        for packet, expected in ((" ", 2), ("Review", 42)):
            result = subprocess.run([sys.executable, "-B", "-m", "delivery.adl_codex", "review"],
                                    capture_output=True, text=True, input=packet)
            self.assertEqual(result.returncode, expected)
            self.assertEqual(result.stdout, "")

    def test_specialists(self):
        for task, model, effort in (("investigate", "gpt-6.2-sol", "medium"),
                                    ("triage", "gpt-6.2-sol", "low"),
                                    ("monitor", "gpt-6-luna", "medium"),
                                    ("design", "gpt-6.3-astra", "medium"),
                                    ("review", "gpt-6.3-astra", "medium")):
            args = self.route(task)
            self.assertEqual(args[args.index("--model")+1], model)
            self.assertIn(f'model_reasoning_effort="{effort}"', args)
            guide = Path(".agents/skills/adl/references/candidate-review.md").read_text()
            self.assertEqual(guide in args[-1], task == "review")
            self.assertIn("Check evidence", args[-1])
            self.assertIn("--ephemeral", args)
            self.assertEqual(args[args.index("--sandbox")+1], "read-only")
