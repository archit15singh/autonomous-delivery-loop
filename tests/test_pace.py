import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from delivery.pace import batch, pace


class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p = Path(d.name)
        self.rows = [
            {"name": "task" + str(i), "args": ["investigate"], "packet": str(i)}
            for i in range(3)
        ]

    def test_staged(self):
        batch.submit(self.p, self.rows)
        self.assertEqual(len(list(self.p.glob("*.ready"))), 3)
        self.assertEqual(
            json.loads((self.p / "task0.ready").read_text())["args"], ["investigate"]
        )
        with self.assertRaises(ValueError):
            batch.submit(self.p, [dict(self.rows[0], name="extra", packet="extra")])

    def test_duplicates(self):
        for bad in [
            self.rows[0],
            dict(self.rows[1], packet="0"),
            dict(self.rows[1], name="../escape"),
            dict(self.rows[1], args=["resume"]),
        ]:
            with self.assertRaises(ValueError):
                batch.submit(self.p, [self.rows[0], bad])
            self.assertFalse(list(self.p.iterdir()))

    def test_backlog(self):
        batch.submit(self.p, self.rows[:2])
        a = self.p / "task0.done"
        (self.p / "task0.ready").rename(a)
        a.with_suffix(".out").touch()
        os.utime(a, (10, 10))
        os.utime(a.with_suffix(".out"), (95, 95))
        result = pace.utilization(self.p, 0, 200, [(80, "investigate")])
        self.assertEqual(result["busy_s"], 15)
        self.assertFalse(result["empty_over_60s"])
        self.assertEqual(result["ready"], 1)

    def test_pause(self):
        (self.p / "campaign.json").write_text('{"status":"paused"}')
        (self.p / "focus.json").write_text('{"review_at":"2035-01-01T00:00:00Z"}')
        self.assertEqual(pace.watch(self.p, self.p, 0), "control or cutoff")

    def test_workflows(self):
        def git(*args):
            return subprocess.check_output(
                ["git", "-C", self.p, *args], text=True
            ).strip()

        git("init", "-q")

        def commit():
            git("add", ".")
            git(
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "commit",
                "-qm",
                "test",
            )
            return git("rev-parse", "HEAD")

        (self.p / "a").touch()
        old = commit()
        (self.p / ".github/workflows").mkdir(parents=True)
        (self.p / ".github/workflows/build.yml").touch()
        with self.assertRaises(ValueError):
            batch.preflight(self.p, old, commit())

    def test_meter(self):
        import sqlite3

        from delivery.pace.meter import measure

        root = self.p / "pace"
        (root / "jobs").mkdir(parents=True)
        start = "2025-01-01T00:00:00Z"
        at = "2025-01-02T01:00:00Z"

        def write(path, data):
            path.write_text(json.dumps(data))

        write(
            root / "run.json", {"owner": "a", "supervisors": ["s", "a"], "start": start}
        )
        write(self.p / "focus.json", {"review_at": "2025-01-03T00:00:00Z"})
        write(
            self.p / "queue-scan-health.json",
            {"at": at, "board": "fresh", "phase": "complete", "exit": 0},
        )
        url = "https://github.com/example/example/pull/1"
        write(
            self.p / "queue-live-board.json",
            [
                {
                    "url": url,
                    "state": "MERGED",
                    "created_at": start,
                    "merged_at": start,
                    "merge_commit": "abc",
                }
            ],
        )
        receipt = json.dumps(
            {
                "url": url,
                "head": "a" * 40,
                "verified": start,
                "proof": "tested revision",
            }
        )
        (root / "verified-repairs.jsonl").write_text(receipt + "\n" + receipt)
        index = self.p / "index"
        db = sqlite3.connect(index)
        db.executescript(
            "CREATE TABLE threads(id,rollout_path); CREATE TABLE thread_spawn_edges(parent_thread_id,child_thread_id);"
        )
        for name in ["a", "s"]:
            path = self.p / name
            tokens = {
                "total_tokens": 1000,
                "input_tokens": 1000,
                "cached_input_tokens": 0,
                "output_tokens": 0,
            }
            path.write_text(
                "\n".join(
                    json.dumps(r, separators=(",", ":"))
                    for r in [
                        {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
                        {
                            "timestamp": start,
                            "payload": {
                                "type": "token_count",
                                "info": {
                                    "total_token_usage": tokens,
                                    "last_token_usage": tokens,
                                },
                            },
                        },
                    ]
                )
            )
            db.execute("insert into threads values(?,?)", (name, str(path)))
        db.commit()
        db.close()
        result = measure(self.p, index)
        self.assertEqual(
            result["credits_by_role_est"], {"supervision": 0.05, "owner": 0.05}
        )
        self.assertEqual(result["estimated_credits_per_verified_repair"], 0.1)
        self.assertEqual(result["pr_metrics"]["merged_24h"], 1)

        owner = self.p / "a"
        events = [json.loads(line) for line in owner.read_text().splitlines()]
        owner.write_text("\n".join(map(json.dumps, events)))
        self.assertEqual(measure(self.p, index)["standard_credits_est"], 0.1)

        with owner.open("a") as stream:
            stream.write('\n{"type":"turn_context",')
        partial = measure(self.p, index)
        self.assertEqual(partial["usage_gaps"], ["a"])
        self.assertIsNone(partial["estimated_savings_pct"])

        events[0]["payload"]["model"] = "unpriced"
        owner.write_text("\n".join(json.dumps(e, separators=(",", ":")) for e in events))
        unknown = measure(self.p, index)
        self.assertEqual(unknown["tokens_input_cached_output"]["unpriced"], [1000, 0, 0])
        self.assertIsNone(unknown["standard_credits_est"])
        self.assertIsNone(unknown["credits_by_role_est"]["owner"])
        self.assertEqual(unknown["credits_by_role_est"]["supervision"], 0.05)
        self.assertIsNone(unknown["estimated_credits_per_verified_repair"])
        self.assertIn("unpriced", unknown["unpriced_models"])

    def test_same_batch_receipts_and_cross_window(self):
        batch.submit(self.p, self.rows)
        for i, path in enumerate(sorted(self.p.glob("*.ready"))):
            os.utime(path, (10, 10))
            path.rename(path.with_suffix(".done"))
            out = path.with_suffix(".out")
            out.touch()
            os.utime(out, (30 + i * 20, 30 + i * 20))
        launches = [(t, "investigate") for t in [20, 40, 60]]
        report = pace.utilization(self.p, 0, 80, launches)
        self.assertEqual((report["matched"], report["busy_s"]), (3, 30))
        self.assertEqual(pace.utilization(self.p, 45, 80, launches)["busy_s"], 15)
        extra = launches + [(21, "investigate")]
        self.assertEqual(pace.utilization(self.p, 0, 80, extra)["unmatched"], 1)

    def test_reserve_is_bounded_and_guarded(self):
        from delivery.pace.lane import take

        batch.submit(self.p, self.rows, "first", reserve=True)
        with self.assertRaises(ValueError):
            batch.submit(
                self.p,
                [{"name": "extra", "args": ["investigate"], "packet": "other"}],
                "first",
                reserve=True,
            )
        with self.assertRaises(ValueError):
            take(self.p, "next")
        self.assertEqual(len(list(self.p.glob("*.reserve"))), 3)
        job = take(self.p, "first")
        self.assertEqual(job.name, "task0.running")
        self.assertEqual(len(list(self.p.glob("*.ready"))), 2)
        with self.assertRaises(ValueError):
            take(self.p, "first")
        job.rename(job.with_suffix(".failed"))
        with self.assertRaises(ValueError):
            take(self.p, "first")

    def test_watch_low_water(self):
        (self.p / "campaign.json").write_text('{"status":"running"}')
        (self.p / "focus.json").write_text('{"review_at":"2099-01-01T00:00:00Z"}')
        (self.p / "jobs").mkdir()
        (self.p / "jobs/task.running").touch()
        self.assertEqual(pace.watch(self.p, self.p, 0), "refill worker queue")

    def test_registration_rollover_and_pause(self):
        import sys

        from tests import test_campaign

        c = test_campaign.CampaignTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.claim("start", "--owner", "previous")

        def register(owner):
            return subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "delivery.pace.session",
                    "--owner",
                    owner,
                    "--register-only",
                ],
                check=False,
                cwd=c.state,
                env=c.env,
                capture_output=True,
                timeout=10,
            ).returncode

        self.assertEqual(register("previous"), 0)
        root = c.state / "pace"
        original = pace.read(root / "run.json")
        c.call("pause")
        self.assertNotEqual(register("previous"), 0)
        c.claim("resume", "--owner", "current")
        self.assertNotEqual(register("previous"), 0)
        self.assertEqual(register("current"), 0)
        cfg = pace.read(root / "run.json")
        self.assertEqual(cfg["owners"], ["current", "previous"])
        self.assertEqual(cfg["start"], original["start"])
        self.assertEqual(cfg["owner"], "current")

    def test_serial_refill_and_named_receipts(self):
        from delivery.pace.lane import take

        batch.submit(self.p, self.rows, "first")
        more = [
            {"name": f"reserve{i}", "packet": f"more{i}", "args": ["investigate"]}
            for i in range(3)
        ]
        batch.submit(self.p, more, "first", reserve=True)
        launches = []
        for i in range(6):
            job = take(self.p, "first")
            self.assertEqual(len(list(self.p.glob("*.running"))), 1)
            self.assertEqual(len(list(self.p.glob("*.ready"))), min(3, 5 - i))
            os.utime(job, (5, 5))
            launches.append((10 + i * 10, "investigate", job.stem))
            out = job.with_suffix(".out")
            out.touch()
            os.utime(out, (19 + i * 10, 19 + i * 10))
            job.rename(job.with_suffix(".done"))
        self.assertIsNone(take(self.p, "first"))
        result = pace.utilization(self.p, 0, 100, launches)
        self.assertEqual((result["matched"], result["busy_s"]), (6, 54))
        self.assertEqual(pace.utilization(self.p, 0, 100, launches[1:])["unmatched"], 1)

    def test_patch_priority_and_claim_boundary(self):
        from delivery.pace.lane import take

        args = [
            "worker",
            "--primary",
            "one/a",
            "--item",
            "test",
            "--base",
            "a" * 40,
            "--repo",
            "/repo",
            "--output",
            "/out",
            "--allow",
            "file",
        ]
        patch = {"name": "zzz", "packet": "regression", "args": args}
        with self.assertRaises(ValueError):
            batch.submit(self.p, [patch], "current", reserve=True)
        batch.submit(self.p, [self.rows[0], patch], "current")
        self.assertEqual(take(self.p, "current").stem, "zzz")
        (self.p / "campaign.json").write_text('{"claimed_at":"2025-01-01T00:00:00Z"}')
        self.assertEqual(pace.window_start(self.p, 0), 1735689600)

    def test_disposable_session_drains_and_stops(self):
        import sys
        import time

        from tests import test_campaign

        c = test_campaign.CampaignTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.claim("start", "--owner", "test-owner")
        c.env.update(
            HOME=str(c.state),
            PATH=f"{c.state}:{os.environ['PATH']}",
            GITHUB_ACTIONS="false",
        )
        fake = c.state / "codex"
        fake.write_text("""#!/usr/bin/env python3
import json,os,sys,pathlib
assert 'ADL_RUN_ID' not in os.environ
assert 'gpt-6.2-sol' in sys.argv
assert 'model_reasoning_effort="medium"' in sys.argv
pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text('fixture')
print(json.dumps(dict(type='thread.started',thread_id='fake')))
print(json.dumps(dict(type='turn.started')))
print(json.dumps(dict(type='turn.completed',usage=dict(input_tokens=100,cached_input_tokens=20,output_tokens=7))))
""")
        fake.chmod(0o700)
        base = [sys.executable, "-B", "-m"]
        session = [*base, "delivery.pace.session", "--owner", "test-owner"]
        subprocess.run(
            [*session, "--register-only"],
            cwd=c.state,
            env=c.env,
            check=True,
            timeout=10,
        )
        for action, rows in (("submit", self.rows[:1]), ("reserve", self.rows[1:])):
            subprocess.run(
                [*base, "delivery.pace.batch", action],
                input=json.dumps(rows),
                text=True,
                cwd=c.state,
                env=c.env,
                check=True,
                timeout=10,
            )
        root = c.state / "pace"
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen(
                session, cwd=c.state, env=c.env, stdout=log, stderr=log
            )
            try:
                until = time.monotonic() + 15
                while time.monotonic() < until and proc.poll() is None:
                    if (root / "pace.json").exists() and len(
                        list((root / "jobs").glob("*.done"))
                    ) == 3:
                        break
                    time.sleep(0.1)
            finally:
                c.call("pause")
                try:
                    proc.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    self.fail("lane stayed active after pause")
            log.seek(0)
            self.assertEqual(
                len(list((root / "jobs").glob("*.done"))), 3, log.read().decode()
            )
            self.assertTrue((root / "pace.json").exists())
            self.assertEqual(
                {
                    pace.read(p)["pace_job"]
                    for p in (c.state / "codex-usage").glob("*.json")
                },
                {"task0", "task1", "task2"},
            )
