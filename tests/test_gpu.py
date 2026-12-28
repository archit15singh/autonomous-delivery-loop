"""Offline fixtures only. No provider account or CUDA required."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock

from delivery import campaign, gpu, gpu_worker
from delivery.upstream_next import read, write


class GPUCase(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.pointer = mock.patch.object(campaign, "POINTER", self.root / "pointer")
        write(self.pointer.start(), str(self.root))
        self.addCleanup(self.pointer.stop)
        self.env = mock.patch.dict("os.environ", ADL_RUN_ID="owner")
        self.env.start()
        self.addCleanup(self.env.stop)
        now = datetime.now(timezone.utc)
        self.focus = dict(started_at=(now - timedelta(hours=1)).isoformat(),
                          review_at=(now + timedelta(hours=1)).isoformat(),
                          repositories=[dict(repository="example/model")])
        (self.root / "authorization.md").write_text("test")
        self.bind()
        self.args = SimpleNamespace(repo="example/model", revision="a" * 40,
                                    test="tests/test_model.py", select="cuda", expect=1, seconds=600)
        self.api = mock.Mock()
        self.api.get_config_value.return_value = "tester"
        self.api.quota_view.return_value.gpu_quota = SimpleNamespace(
            time_used=timedelta(), total_time_allowed=timedelta(hours=1))
        self.api.kernels_push.side_effect = self.accept
        self.api.kernels_status.return_value.status.name = "COMPLETE"

    def bind(self):
        write(self.root / "focus.json", self.focus)
        write(self.root / campaign.CONTROL, dict(status="running", run_id="owner",
                                                 authority=campaign.authority(self.root, self.focus)))

    def accept(self, tmp, timeout, acc):
        self.assertEqual((timeout, acc), ("600", "NvidiaTeslaT4"))
        metadata = read(Path(tmp) / "kernel-metadata.json", {})
        self.assertTrue(metadata["is_private"] and metadata["enable_gpu"])
        self.assertEqual({p.name for p in Path(tmp).iterdir()}, {"run.py", "kernel-metadata.json"})
        src = (Path(tmp) / "run.py").read_text()
        compile(src, "run.py", "exec")
        self.assertIn(self.args.revision, src)
        return SimpleNamespace(ref=metadata["id"], version_number=7, error=None)

    def submit(self):
        return gpu.submit(self.api, self.root, self.args)

    def test_collect_exact_version_and_keep_evidence(self):
        job = self.submit()["job"]
        result = dict(job=job, head=job["revision"], exit=0, torch="2", cuda="12",
                      devices=["T4"], cases=["test_cuda"], incomplete=[])
        for key, value in (("job", {}), ("head", "b"*40), ("exit", 1), ("devices", []),
                           ("cuda", None), ("cases", []), ("incomplete", ["test_cuda"])):
            self.assertFalse(gpu.verified(job, dict(result, **{key: value})))

        def download(handle, folder, **kwargs):
            self.assertEqual(handle, job["ref"] + "/7")
            write(Path(folder) / "adl.json", result)
            (Path(folder) / "adl.log").write_text("1 passed")

        self.api.kernels_output.side_effect = download
        self.assertEqual(gpu.poll(self.api, self.root, True)["status"], "passed")
        self.api.kernels_status.assert_called_once_with(job["ref"] + "/7")
        self.assertEqual(gpu.poll(self.api, self.root, True)["status"], "passed")
        self.api.kernels_output.assert_called_once()

    def test_timeouts_do_not_duplicate_jobs(self):
        self.api.kernels_push.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.submit()
        with self.assertRaisesRegex(ValueError, "Reconcile"):
            self.submit()
        with self.assertRaisesRegex(ValueError, "uncertain"):
            gpu.poll(self.api, self.root, False)
        self.api.kernels_push.assert_called_once()

    def test_queue_and_missing_evidence(self):
        self.submit()
        self.api.kernels_status.return_value.status.name = "RUNNING"
        self.assertEqual(gpu.poll(self.api, self.root, True)["status"], "RUNNING")
        self.api.kernels_output.assert_not_called()
        self.api.kernels_status.return_value.status.name = "COMPLETE"
        with self.assertRaisesRegex(ValueError, "Missing"):
            gpu.poll(self.api, self.root, True)
        with self.assertRaisesRegex(ValueError, "Reconcile"):
            self.submit()

    def test_scope_pause_cutoff_and_quota(self):
        for field, value in (("repo", "other/model"), ("revision", "main"), ("seconds", 9999),
                             ("test", "../bad.py"), ("expect", 0)):
            with self.subTest(field=field), mock.patch.object(self.args, field, value), self.assertRaises(ValueError):
                self.submit()
        self.focus["review_at"] = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()
        self.bind()
        with self.assertRaisesRegex(ValueError, "time"):
            self.submit()
        write(self.root / campaign.CONTROL, {"status": "paused"})
        with self.assertRaisesRegex(ValueError, "ownership"):
            self.submit()
        self.api.quota_view.return_value.gpu_quota.time_used = timedelta(hours=1)
        with self.assertRaisesRegex(ValueError, "quota"):
            self.submit()
        self.api.quota_view.return_value.gpu_quota = None
        with self.assertRaisesRegex(ValueError, "Unknown"):
            self.submit()
        self.api.kernels_push.assert_not_called()

    def test_worker_refuses_expired_queue_before_fetch(self):
        from contextlib import chdir
        with chdir(self.root), mock.patch.object(gpu_worker.subprocess, "run") as run:
            gpu_worker.execute(dict(cutoff=datetime.now(timezone.utc).isoformat(), seconds=600))
            self.assertEqual(read(Path("adl.json"), {})["exit"], 1)
            run.assert_not_called()

    def test_worker_reports_skips_and_nonzero_exit(self):
        from contextlib import chdir
        from subprocess import CalledProcessError
        job = self.submit()["job"]
        torch = mock.MagicMock()
        torch.cuda.device_count.return_value = 1
        torch.cuda.get_device_name.return_value = "fixture"
        torch.__version__ = torch.version.cuda = "fixture"

        def run(args, **kwargs):
            if "pytest" in args and "-v" in args:
                Path("tests.xml").write_text('<testsuite><testcase name="cuda"><skipped/></testcase></testsuite>')

        with chdir(self.root), mock.patch.dict("sys.modules", torch=torch), \
                mock.patch.object(gpu_worker.subprocess, "check_output", return_value=job["revision"]), \
                mock.patch.object(gpu_worker.subprocess, "run", side_effect=run) as command:
            gpu_worker.execute(job)
            result = read(Path("adl.json"), {})
            self.assertEqual(result["incomplete"], ["cuda"])
            self.assertFalse(gpu.verified(job, result))
            command.side_effect = CalledProcessError(42, "fixture")
            gpu_worker.execute(job)
            self.assertEqual(read(Path("adl.json"), {})["exit"], 42)
