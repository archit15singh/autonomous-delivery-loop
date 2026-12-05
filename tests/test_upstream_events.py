import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from delivery.upstream_events import dispatch
from delivery.upstream_next import project, read, write


class UpstreamEventTests(unittest.TestCase):
    def test_unchanged_snapshot_and_new_backburner_feedback(self):
        url = "https://github.com/example/repo/pull/1"
        row = {"url": url, "repository": "example/repo", "tier": "backburner",
               "head": "first", "ci_action": "await_maintainer_review"}
        focus = {"review_at": "2099-01-01T00:00:00Z",
                 "repositories": [{"repository": "example/repo"}]}
        board = {"pull_requests": [row], "focus": focus}

        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            runner = state / "runner"
            runner.write_text(
                '#!/bin/sh\ncat >> "$1/received"\nprintf "\\n" >> "$1/received"\n'
                "echo '{\"outcome\":\"blocked\",\"evidence\":\"fixture\"}'\n")
            runner.chmod(0o700)
            write(state / "focus.json", focus)
            report = project(board, {}, {}, "first")
            write(state / "next-steps.json", report)
            dispatch(state, str(runner))  # The one scheduled intake pass.
            dispatch(state, str(runner))
            received = state / "received"
            self.assertEqual(len(received.read_text().splitlines()), 1)

            row["review"] = {"action": "inspect_review_feedback"}
            report = project(board, {}, report, "second")
            write(state / "next-steps.json", report)
            dispatch(state, str(runner))
            dispatch(state, str(runner))
            events = [json.loads(line) for line in received.read_text().splitlines()]
            self.assertEqual(len(events), 2)
            self.assertEqual(events[1]["action"]["tier"], "backburner")
            self.assertEqual(events[1]["action"]["owner"], "contributor")
            self.assertEqual(events[1]["action"]["state"], "changes_requested")

    def test_timed_out_runner_is_visible_and_not_retried(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            write(state / "focus.json", {"review_at": "2099-01-01T00:00:00Z"})
            write(state / "next-steps.json", {"items": []})
            with patch("delivery.upstream_events.subprocess.run",
                       side_effect=subprocess.TimeoutExpired(["/runner"], 1)) as run:
                with self.assertRaises(subprocess.TimeoutExpired):
                    dispatch(state, "/runner", timeout=1)
                dispatch(state, "/runner", timeout=1)
            run.assert_called_once()
            (record,) = read(state / "upstream-events.json", {}).values()
            self.assertEqual(record["interruption"], {"reason": "runner_timeout", "timeout_seconds": 1})

    def test_base_advance_invalidates_branch_refresh_evidence(self):
        from datetime import datetime, timezone
        from delivery.upstream_events import next_event

        now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        focus = {"review_at": "2099-01-01T00:00:00Z"}
        row = {"url": "https://github.com/example/repo/pull/2",
               "repository": "example/repo", "tier": "backburner",
               "head": "same-head", "base": "old-base", "ci_action": "check_branch_update"}
        board = {"pull_requests": [row]}
        first = project(board, {}, {}, "first")
        event = next_event(first, focus, {}, now)
        seen = {event["id"], "intake:2026-12-04"}
        self.assertIsNone(next_event(first, focus, seen, now))

        row["base"] = "new-base"
        second = project(board, {}, first, "second")
        self.assertEqual(next_event(second, focus, seen, now)["kind"], "action")

    def test_configured_cutoff_collects_evidence_once_without_a_runner(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            cutoff = "2000-01-01T00:00:00Z"
            write(state / "focus.json", {"review_at": cutoff, "author": "example"})
            with patch("delivery.upstream_events.audit", return_value={"cutoff": cutoff}) as audit:
                dispatch(state)
                dispatch(state)
            self.assertEqual(audit.call_count, 1)
            self.assertEqual(read(state / "cutoff-github.json", {}), {"cutoff": cutoff})

    def test_cutoff_queues_once_without_a_runner(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            write(state / "focus.json", {"review_at": "2000-01-01T00:00:00Z"})
            dispatch(state)
            dispatch(state)
            records = read(state / "upstream-events.json", {})
            self.assertEqual([r["event"]["kind"] for r in records.values()], ["cutoff"])
