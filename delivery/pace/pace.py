"""Local ADL telemetry. No GitHub requests, dispatch, or campaign mutations."""

import datetime as dt
import json
import time

from delivery.campaign import active


def read(path):
    return json.loads(path.read_text())


def utilization(jobs, start, end, launches):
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
            hits = [s for s, k in launches if k == task and queued <= s <= finish]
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
        "empty_over_60s": not waiting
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
    while True:
        if (
            read(state / "campaign.json") != initial
            or initial["status"] != "running"
            or time.time() >= cutoff
        ):
            return "control or cutoff"
        if any(jobs.glob("*.failed")):
            return "worker failure"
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
