"""Schedule bounded campaign passes and keep an auditable event outbox."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import subprocess

from .upstream_cutoff import audit
from .upstream_next import read, select_next, write

OUTCOMES = {"advanced", "verified", "decision", "no_candidate", "blocked"}


def next_event(report, focus, completed, now):
    cutoff = datetime.fromisoformat(focus["review_at"])
    if now >= cutoff:
        event = {"id": "cutoff:" + focus["review_at"], "kind": "cutoff"}
        return None if event["id"] in completed else event

    items = []
    for item in report["items"]:
        if not item["runnable"]:
            continue
        if item["kind"] == "pull_request":
            key = [item[k] for k in ("id", "head", "signal", "evidence")]
        else:
            key = [item["id"], item["state"], item["history"][-1]["at"]]
        event_id = json.dumps(key)
        if event_id not in completed:
            items.append((item, event_id))
    action = select_next({"items": [item for item, _ in items]})
    if action:
        event_id = next(event_id for item, event_id in items if item is action)
        return {"id": event_id, "kind": "action", "action": action}

    day = now.astimezone(cutoff.tzinfo).date().isoformat()
    event = {"id": "intake:" + day, "kind": "intake", "candidate_limit": 1}
    return None if event["id"] in completed else event


def dispatch(state, runner=None):
    path = state / "upstream-events.json"
    with (state / ".upstream-events.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = read(path, {})
        report = read(state / "next-steps.json", {})
        focus = read(state / "focus.json", {})
        if not focus:
            return
        now = datetime.now(timezone.utc)
        repositories = {entry["repository"].casefold() for entry in focus.get("repositories", [])}
        for item in report.get("items", []):
            if (item["state"] != "merged" or not item.get("merge_commit")
                    or item["repository"].casefold() not in repositories):
                continue
            event_id = "merged:" + item["id"] + ":" + item["merge_commit"]
            if event_id not in ledger:
                event = {"id": event_id, "kind": "merge", "action": item}
                ledger[event_id] = {"event": event, "queued_at": now.isoformat()}
                write(path, ledger)
        seen = {key for key, record in ledger.items() if "result" in record}
        event = next_event(report, focus, seen, now)
        if runner and now < datetime.fromisoformat(focus["review_at"]):
            pending_merge = next((record["event"] for record in ledger.values()
                                  if record["event"]["kind"] == "merge" and "result" not in record), None)
            if pending_merge:
                event = pending_merge
        if event and event["kind"] == "cutoff" and focus.get("author"):
            evidence = state / "cutoff-github.json"
            if not evidence.exists() or read(evidence, {}).get("cutoff") != focus["review_at"]:
                write(evidence, audit(focus, focus["author"], now))
        if not event or (not runner and event["id"] in ledger):
            return
        record = ledger.setdefault(event["id"], {"event": event, "queued_at": now.isoformat()})
        write(path, ledger)
        if not runner:
            return
        result = subprocess.run([runner, str(state.resolve())], input=json.dumps(event),
                                text=True, stdout=subprocess.PIPE, check=True)
        outcome = json.loads(result.stdout)
        allowed = {"verified"} if event["kind"] == "cutoff" else OUTCOMES
        if (outcome.get("outcome") not in allowed or
                not isinstance(outcome.get("evidence"), str) or not outcome["evidence"].strip()):
            raise ValueError("Runner must return a supported outcome and nonempty evidence")
        record["result"] = outcome
        write(path, ledger)
        if outcome["outcome"] in {"advanced", "verified", "decision"}:
            print(json.dumps(outcome))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--runner", help="Executable receiving one JSON event on stdin")
    args = parser.parse_args()
    dispatch(args.state, args.runner)


if __name__ == "__main__":
    main()
