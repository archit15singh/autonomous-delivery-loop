"""Local ADL telemetry. No GitHub requests, dispatch, or campaign mutations."""

import datetime as dt
import json
import time
from bisect import bisect_left

from delivery.campaign import active


def read(path):
    return json.loads(path.read_text())


def window_start(state, start):
    """Keep the cost cohort intact while measuring the current claim."""
    control = state / "campaign.json"
    if control.exists():
        claimed = read(control).get("claimed_at")
        if claimed:
            return max(start, dt.datetime.fromisoformat(claimed).timestamp())
    return start


def utilization(jobs, start, end, launches):
    # Legacy packets may all have the same enqueue time. On one serial lane
    # each launch must follow the preceding output, even outside this window.
    finishes = sorted(p.stat().st_mtime for p in jobs.glob("*.out") if p.exists())
    reserve = len(list(jobs.glob("*.reserve")))
    by_job = {}
    legacy = []
    for at, kind, *label in launches:
        if label and label[0]:
            by_job.setdefault((label[0], kind), []).append(at)
        else:
            legacy.append((at, kind))
    # Packet mtime is enqueue time. Only actual launcher starts count as busy.
    spans, waiting, unmatched = [], [], 0
    for f in list(jobs.iterdir()):
        if f.suffix not in (
            ".running",
            ".done",
            ".no-change",
            ".failed",
            ".fetch-error",
            ".ready",
        ):
            continue
        try:
            queued = f.stat().st_mtime
            out = f.with_suffix(".out")
            if f.suffix == ".ready":
                waiting.append(f.stem)
                continue
            finish = (
                out.stat().st_mtime
                if out.exists()
                else end
                if f.suffix == ".running"
                else 0
            )
            if finish <= start or queued >= end:
                continue
            task = read(f)["args"][0]
            index = bisect_left(finishes, finish)
            lower = max(queued, finishes[index - 1] if index else queued)
            hits = [
                at for at in by_job.get((f.stem, task), []) if lower <= at <= finish
            ]
            if not hits:
                hits = [s for s, k in legacy if k == task and lower <= s <= finish]
            if len(hits) != 1:
                unmatched += 1
                continue
            spans.append((max(start, hits[0]), min(end, finish), task))
        except FileNotFoundError:
            continue
    cursor, busy, gaps = start, 0, []
    for a, b, _ in sorted(spans):
        gaps.append(max(0, a - cursor))
        busy += max(0, b - max(a, cursor))
        cursor = max(cursor, b)
    gaps.append(end - cursor)
    return {
        "window_s": round(end - start),
        "busy_s": round(busy, 1),
        "busy_pct": round(100 * busy / (end - start), 1) if end > start else None,
        "longest_idle_s": round(max(gaps), 1),
        "idle_s": round(end - cursor, 1),
        "reserve": reserve,
        "refill_due": len(waiting) + reserve <= 1,
        "empty_over_60s": not waiting
        and not reserve
        and end - cursor >= 60
        and not any(jobs.glob("*.running")),
        "ready": len(waiting),
        "matched": len(spans),
        "unmatched": unmatched,
        "patch_attempts": sum(k == "worker" for _, _, k in spans),
    }


def watch(root, state, seconds=900):
    jobs = root / "jobs"
    until = time.monotonic() + seconds
    initial = read(state / "campaign.json")
    cutoff = dt.datetime.fromisoformat(
        read(state / "focus.json")["review_at"]
    ).timestamp()

    def events():
        return {
            p.name: p.stat().st_mtime_ns
            for p in (state / "agent-pass.json", state / "queue-scan-health.json")
            if p.exists()
        }

    before = events()
    supplied = (
        any(jobs.glob("*.running"))
        or any(jobs.glob("*.ready"))
        or any(jobs.glob("*.reserve"))
    )
    while True:
        if (
            read(state / "campaign.json") != initial
            or initial["status"] != "running"
            or time.time() >= cutoff
        ):
            return "control or cutoff"
        if any(jobs.glob("*.failed")):
            return "worker failure"
        if (
            supplied
            and sum(1 for f in jobs.iterdir() if f.suffix in {".ready", ".reserve"})
            <= 1
        ):
            return "refill worker queue"
        if events() != before:
            return "pass or scan changed"
        if time.monotonic() >= until:
            return "periodic summary"
        time.sleep(max(0, min(3, until - time.monotonic())))


if __name__ == "__main__":
    import sys

    state = active()
    print(
        watch(
            state / "pace",
            state,
            seconds=int(sys.argv[1]) if len(sys.argv) > 1 else 900,
        )
    )
