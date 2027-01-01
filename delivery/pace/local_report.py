"""Event-driven local telemetry. Never starts scans, dispatches, or contacts agents."""

import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
import time

from delivery.campaign import active

from .pace import read, utilization


def snapshot(reason, ROOT, STATE):
    now = time.time()
    start = dt.datetime.fromisoformat(read(ROOT / "run.json")["start"]).timestamp()
    launches = []
    for path in (STATE / "codex-usage").glob("*.json"):
        if path.stat().st_mtime < now - 2700:
            continue
        row = read(path)
        launches.append(
            (dt.datetime.fromisoformat(row["started"]).timestamp(), row["task"])
        )
    result = {"at": dt.datetime.now(dt.UTC).isoformat(), "reason": reason}
    for width in (300, 900, 1800):
        result[str(width // 60) + "m"] = utilization(
            ROOT / "jobs", max(start, now - width), now, launches
        )
    result["running"] = [p.stem for p in (ROOT / "jobs").glob("*.running")]
    result["failed"] = [p.stem for p in (ROOT / "jobs").glob("*.failed")]
    return result


def run():
    STATE = active()
    ROOT = STATE / "pace"
    os.umask(0o077)
    lock = (ROOT / "report.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    original = read(STATE / "campaign.json")
    cutoff = dt.datetime.fromisoformat(
        read(STATE / "focus.json")["review_at"]
    ).timestamp()
    if original["owner"] != read(ROOT / "run.json")["owner"]:
        raise ValueError("Owner mismatch")
    previous = None
    due = 0
    history = ROOT / "pace-history.jsonl"
    while (
        time.time() < cutoff
        and read(STATE / "campaign.json") == original
        and original["status"] == "running"
    ):
        key = tuple(
            p.stat().st_mtime_ns
            for p in (
                ROOT / "jobs",
                STATE / "agent-pass.json",
                STATE / "queue-scan-health.json",
            )
        )
        if key != previous or time.monotonic() >= due:
            row = snapshot("local change" if key != previous else "timer", ROOT, STATE)
            if time.monotonic() >= due:
                result = json.loads(
                    subprocess.check_output(
                        [sys.executable, "-B", "-m", "delivery.pace.meter"]
                    )
                )
                row["summary"] = {
                    k: result.get(k)
                    for k in (
                        "credits_by_role_est",
                        "usage_gaps",
                        "pr_metrics",
                        "verified_repairs",
                        "estimated_credits_per_verified_repair",
                        "estimated_credits_per_accepted_new_pr",
                    )
                }
                due = time.monotonic() + 900
            with history.open("a") as stream:
                print(json.dumps(row), file=stream)
            previous = key
        else:
            row = snapshot("rolling", ROOT, STATE)
        tmp = ROOT / "pace.tmp"
        tmp.write_text(json.dumps(row, indent=2))
        tmp.replace(ROOT / "pace.json")
        time.sleep(10)


if __name__ == "__main__":
    run()
