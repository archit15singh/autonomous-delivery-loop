import runpy
from pathlib import Path
import unittest


needs_full_suite = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "verification" / "ci-impact.py")
)["needs_full_suite"]


class HostedVerificationScopeTests(unittest.TestCase):
    def test_known_queue_and_console_changes_can_use_core_checks(self):
        self.assertFalse(needs_full_suite(["delivery/upstream_loop.py", "tests/test_upstream_loop.py"]))
        self.assertFalse(needs_full_suite(["delivery/console_data.py", "docs/factory-operations.md"]))

    def test_runtime_shared_workflow_and_unknown_paths_run_full_matrix(self):
        for path in ("delivery/stage.py", "delivery/revisions.py", "delivery/upstream.py",
                     ".github/workflows/ci-impact.yml", "delivery/upstream_new_module.py",
                     "verification/pvlib-1606.sh", "contracts/upstream/fixture.json"):
            with self.subTest(path=path):
                self.assertTrue(needs_full_suite(["delivery/upstream_loop.py", path]))
        self.assertTrue(needs_full_suite([]))
