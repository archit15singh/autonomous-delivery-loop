"""Read only archived queues. Compare local PR selection, never infer permission or merges."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from delivery.upstream_brief import describe
from delivery.upstream_next import project


def replay(state):
    history = sorted((state / "queue-history").glob("*.json"))
    if not history:
        raise ValueError("No saved queue observations")
    added, seen, previous = Counter(), set(), {}
    digest = sha256()
    quiet = restored = 0
    for path in history:
        raw = path.read_bytes()
        digest.update(raw)
        board = json.loads(raw)
        stamp = board["observed_at"]
        now = datetime.fromisoformat(stamp)
        focus = board["focus"]
        if not datetime.fromisoformat(focus["started_at"]) <= now < datetime.fromisoformat(focus["review_at"]):
            raise ValueError(f"Outside campaign window at {stamp}")
        scope = {r["repository"].casefold() for r in focus["repositories"]}
        rows = {r["url"]: r for r in board["pull_requests"]}
        if not rows or len(rows) != len(board["pull_requests"]):
            raise ValueError(f"Empty or duplicate roster at {stamp}")
        # Isolate the tier effect. Do not backfill later deferrals, feedback or decisions.
        old = project(board, {}, {}, stamp)["items"]
        new = project(board, {}, {}, stamp, managed=True)["items"]
        before = {s["id"] for s in old if s["runnable"]}
        after = {s["id"] for s in new if s["runnable"]}
        allowed = {k for k, r in rows.items() if r["state"] == "OPEN" and r["tier"] != "held"
                   and r["repository"].casefold() in scope}
        if not before <= after <= allowed:
            raise ValueError(f"Lost existing option or violated scope or hold at {stamp}")
        added.update(after - before)
        restored += bool(after - before)
        seen.update(rows)
        versions = {s["id"]: describe(s, rows, {}, False, False)[1] for s in new}
        quiet += versions == previous
        previous = versions
    return dict(snapshots=len(history), distinct_prs=len(seen), sha256=digest.hexdigest(),
                snapshots_with_additional_local_investigations=restored,
                additional_prs_by_snapshot_count=dict(sorted(added.items())),
                unchanged_pr_evidence_transitions=quiet,
                scope="PR queue only, before deferrals, live feedback, permissions and scan health")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    print(json.dumps(replay(parser.parse_args().state), indent=2))
