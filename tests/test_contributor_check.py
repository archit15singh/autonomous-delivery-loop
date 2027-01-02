import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from delivery.contributor_check import inspect_commits


class ContributorCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        env = patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-q")
        self.git("config", "user.name", "Example Contributor")
        self.git("config", "user.email", "example@users.noreply.github.com")
        self.git("commit", "--allow-empty", "-qm", "base")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def test_checks_earlier_commits_and_redacts_addresses(self):
        self.git("commit", "--allow-empty", "-qm", "first")
        self.git("config", "user.email", "example@example.org")
        self.git("commit", "--allow-empty", "-s", "-qm", "second")
        head, count, errors = inspect_commits(self.repo, "HEAD~2", dco=True, public_email=True)
        self.assertEqual(head, self.git("rev-parse", "HEAD"))
        self.assertEqual(count, 2)
        self.assertEqual(len(errors), 4)
        self.assertTrue(all(line.startswith(self.git("rev-parse", "HEAD^")[:12])
                            and "@" not in line for line in errors))
        self.assertEqual(inspect_commits(self.repo, "HEAD^", dco=True)[2], [])

    def test_unsigned_and_optional_noreply(self):
        self.git("commit", "--allow-empty", "-qm", "first")
        self.assertEqual(inspect_commits(self.repo, "HEAD^")[2], [])
        errors = inspect_commits(self.repo, "HEAD^", require_signature=True)[2]
        self.assertIn("signature", errors[0])

    def test_empty_or_invalid_range(self):
        with self.assertRaises(ValueError):
            inspect_commits(self.repo, "HEAD")
        with self.assertRaises(subprocess.CalledProcessError):
            inspect_commits(self.repo, "unknown")
