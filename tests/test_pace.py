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
