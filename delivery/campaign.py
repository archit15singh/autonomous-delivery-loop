"""Local lifecycle for one explicitly bound agent campaign. Run from the checkout root."""

import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from .upstream_brief import build, load, version
from .upstream_next import read, write

POINTER = Path(".adl/active-campaign")
CONTROL = "campaign.json"


@contextmanager
def lock(path, *, idle=False):
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | (fcntl.LOCK_NB if idle else 0))
        except BlockingIOError:
            raise ValueError(f"Campaign busy ({path.name}). Reconcile running work first.") from None
        yield


def active():
    path = read(POINTER, None)
    if not isinstance(path, str) or not Path(path).is_absolute() or not Path(path, CONTROL).is_file():
        raise ValueError("No bound campaign. From the canonical checkout use campaign bind /absolute/state")
    return Path(path)


def bind(state):
    if not state.is_absolute():
        raise ValueError("Use an absolute campaign directory")
    state = state.resolve(strict=True)
    POINTER.parent.mkdir(exist_ok=True)
    with ExitStack() as stack:
        stack.enter_context(lock(POINTER.with_suffix(".lock")))
        if POINTER.exists() and active() != state:
            raise ValueError("Another campaign is bound. Do not replace an active campaign.")
        for name in (".upstream-events.lock", ".autonomous-loop.lock", ".next-steps.lock", ".campaign.lock"):
            stack.enter_context(lock(state / name, idle=True))
        if not (state / CONTROL).exists():
            report = build(load(state), datetime.now(timezone.utc))
            write(state / CONTROL, dict(status="paused", configured=True, campaign=report["campaign"]))
        write(POINTER, str(state))
    return state


def owner(control):
    if (control.get("status") != "running" or not control.get("run_id")
            or control["run_id"] != os.environ.get("ADL_RUN_ID")):
        raise ValueError("No active ownership for this run. Check campaign status.")


def authority(state, focus):
    return version([focus, (state / "authorization.md").read_text().strip()])


@contextmanager
def owner_guard(state, *, reconcile=False):
    """Serialize only the final local mutation with pause. Never hold over network I/O."""
    with lock(state / ".campaign.lock"):
        control = read(state / CONTROL, {})
        owner(control)
        if active() != state.resolve():
            raise ValueError("Wrong active campaign")
        if not reconcile:
            focus = read(state / "focus.json", {})
            now = datetime.now(timezone.utc)
            if not datetime.fromisoformat(focus["started_at"]) <= now < datetime.fromisoformat(focus["review_at"]):
                raise ValueError("Outside campaign window. Reconcile and audit only.")
            if authority(state, focus) != control.get("authority"):
                raise ValueError("Campaign authority changed. Pause and reconcile before resuming.")
        yield control


@contextmanager
def mutation(state, *, reconcile=False):
    # Callers hold .next-steps.lock, also taken by initial bind.
    if (state / CONTROL).exists():
        with owner_guard(state, reconcile=reconcile):
            yield
    else:
        yield


def signal(report):
    keys = ("versions", "options", "intake", "holds", "unfinished", "warnings", "authorization", "cutoff")
    facts = [report[k] for k in keys]
    if "portfolio" in report:
        facts.append(report["portfolio"])
    return version(facts)


def audit_ready(state, data, report, now, early):
    audit = read(state / ("cutoff-preview.json" if early else "cutoff-github.json"), {})
    cutoff = datetime.fromisoformat(report["cutoff"])
    if (early != (now < cutoff) or audit.get("preview") is not early
            or audit.get("cutoff") != report["cutoff"]
            or audit.get("started_at") != data["focus"]["started_at"]
            or {r["repository"] for r in audit["repositories"]} != set(report["scope"])):
        raise ValueError("Need a matching GitHub audit for this scope and window")
    observed = datetime.fromisoformat(audit["observed_at"])
    if observed > now or observed < (datetime.fromisoformat(report["observed_at"]) if early else cutoff):
        raise ValueError("Stale audit")
    if early and (report["warnings"] or report["open_pr_owners"] or report["intake"]
                  or any(r["open_at_scan"] for r in audit["repositories"])
                  or any(p["state"] not in ("published", "dropped") for p in data["proposals"].values())):
        raise ValueError("Early completion requires fully resolved work")


def host_status(owner):
    """Best effort only. Goal state never grants or revokes ownership."""
    if not owner:
        return "unknown"
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    try:
        db = sqlite3.connect((home / "goals_1.sqlite").absolute().as_uri() + "?mode=ro",
                             uri=True, timeout=0.1)
        try:
            row = db.execute("SELECT status FROM thread_goals WHERE thread_id=?", (owner,)).fetchone()
            return row[0] if row else "unknown"
        finally:
            db.close()
    except sqlite3.Error:
        return "unknown"


def age_seconds(timestamp):
    try:
        return int((datetime.now(timezone.utc) - datetime.fromisoformat(timestamp)).total_seconds())
    except (ValueError, TypeError):
        return None


def held(path):
    """Probe an existing lock without creating files during status."""
    try:
        with path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def health(state, report):
    pace = state / "pace"
    lane, reporter = (held(pace / name) for name in ("lane.lock", "report.lock"))
    busy = held(state / ".heavy.lock")
    job = read(state / "heavy.json", {})
    age = report["pace_age_seconds"]
    problems = []
    if report.get("unfinished") or report.get("warnings"):
        problems.append("reconcile_receipts")
    if not busy and job.get("status") in {"running", "interrupted"}:
        problems.append("interrupted_build")
    if any((pace / "jobs").glob("*.failed")) or (not lane and any((pace / "jobs").glob("*.running"))):
        problems.append("reconcile_jobs")
    if report["status"] == "running":
        if not lane:
            problems.append("missing_worker")
        if not reporter or age is None or not 0 <= age <= 60:
            problems.append("check_reporter")
    elif lane or reporter or busy:
        problems.append("verify_shutdown")
    return dict(worker=lane, reporter=reporter, heavy=busy, problems=problems)


def view(state, control):
    result = {k: v for k, v in control.items() if k not in ("run_id", "signal", "ticket", "authority")}
    result.update(state=str(state), host_status=host_status(control.get("owner")))
    try:
        pulse = read(state / "pace/pace.json", {}).get("at")
    except (ValueError, OSError, AttributeError):
        pulse = None
    result["pace_age_seconds"] = age_seconds(pulse)
    try:
        reviews = read(state / "linkedin/reviews.json", {})
        if (state / "queue-live-board.json").exists():
            focus = read(state / "focus.json", {})
            start = datetime.fromisoformat(focus["started_at"])
            end = datetime.fromisoformat(focus["review_at"])
            result["linkedin_unreviewed"] = [
                row["url"] for row in read(state / "queue-live-board.json", [])
                if row["state"] == "MERGED" and row.get("merged_at")
                and start <= datetime.fromisoformat(row["merged_at"]) < end
                and (not row.get("merge_commit")
                     or (reviews.get(row["url"]) or {}).get("commit") != row["merge_commit"]
                     or not ((reviews.get(row["url"]) or {}).get("reason") or "").strip())
            ]
        result["linkedin_pending"] = [url for url, entry in read(state / "linkedin.json", {}).items()
                                      if not (entry or {}).get("permalink")]
        result["gpu"] = read(state / "gpu/current.json", None)
        report = build(load(state), datetime.now(timezone.utc))
        result["scan_age_seconds"] = age_seconds(report["observed_at"])
        result["audit_only"] = datetime.now(timezone.utc) >= datetime.fromisoformat(report["cutoff"])
        for key in ("last", "warnings", "unfinished", "cutoff", "free_bytes", "observed_at", "open_pr_owners"):
            result[key] = report[key]
    except (ValueError, OSError, KeyError, TypeError) as exc:
        result["warnings"] = [f"Cannot recover brief: {exc}"]
    result["health"] = health(state, result)
    return result


def waiting_for_change(data, report, control):
    # The observer publishes the board before review paths and health.
    # Do not wake on that temporary mismatch. The timer bounds a stalled scan.
    health = data["queue-scan-health"] or {}
    if (health.get("phase") == "complete" and health.get("at")
            and datetime.fromisoformat(health["at"]) < datetime.fromisoformat(report["observed_at"])):
        return True
    return signal(report) == control["signal"]


def transition(state, args):
    cmd = args.command
    with lock(state / ".campaign.lock"):
        control = read(state / CONTROL, {})
        status = control["status"]
        if cmd == "pause":
            if status != "completed":
                control.update(status="paused", reason="Operator pause")
        elif cmd == "steer":
            control["preference"] = args.preference.strip()
        elif cmd in ("start", "resume", "wake") and status == "running":
            return control, {}
        else:
            now = datetime.now(timezone.utc)
            data = load(state)
            report = build(data, now)
            if report["campaign"] != control["campaign"]:
                raise ValueError("Campaign identity changed. Reconcile before proceeding.")
            cutoff = datetime.fromisoformat(report["cutoff"])
            last = report["last"]
            pending = report["unfinished"] or (last and not last.get("result"))
            if cmd in ("start", "resume", "wake"):
                if cmd == "wake":
                    if authority(state, data["focus"]) != control.get("authority"):
                        raise ValueError("Campaign authority changed. Reconcile before resuming.")
                    if status != "waiting" or args.ticket != control["ticket"]:
                        raise ValueError("Wake cancelled or superseded")
                    if now < min(cutoff, datetime.fromisoformat(control["until"])):
                        if waiting_for_change(data, report, control):
                            return control, {}
                elif status not in ("paused", "blocked", "waiting") or (cmd == "start" and not control.get("configured")):
                    raise ValueError("Start cannot override a pause. Check status before explicit resume.")
                if not data["authorization"] or data["engagement-holds"] is None:
                    raise ValueError("Need current authorization and holds")
                if now < datetime.fromisoformat(data["focus"]["started_at"]):
                    raise ValueError("Campaign has not started")
                with lock(state / ".autonomous-loop.lock", idle=True):
                    control.update(status="running", owner=args.owner, run_id=uuid4().hex,
                                   authority=authority(state, data["focus"]), claimed_at=now.isoformat())
                    control.pop("reason", None)
            else:
                owner(control)
                if cmd == "check":
                    if authority(state, data["focus"]) != control.get("authority"):
                        raise ValueError("Campaign authority changed")
                    return control, {}
                if not args.reason.strip():
                    raise ValueError("Provide a reason")
                if cmd != "block" and pending:
                    raise ValueError("Reconcile pending work first")
                if cmd == "wait":
                    until = min(datetime.fromisoformat(args.until), cutoff)
                    if (until <= now or not last or not last.get("cleanup")
                            or datetime.fromisoformat(last["at"]) < datetime.fromisoformat(control["claimed_at"])):
                        raise ValueError("Record a result and cleanup, then choose a future wake before cutoff")
                    control.update(status="waiting", ticket=uuid4().hex, signal=signal(report), until=until.isoformat())
                elif cmd == "complete":
                    audit_ready(state, data, report, now, args.early)
                    control.update(status="completed")
                elif cmd == "block":
                    control.update(status="blocked")
                control["reason"] = args.reason
        if cmd != "steer":
            control.pop("configured", None)
            if control["status"] != "running":
                control.pop("run_id", None)
                if "owner" in control:
                    control["previous_owner"] = control.pop("owner")
            if control["status"] != "waiting":
                for key in ("ticket", "signal", "until"):
                    control.pop(key, None)
        control["updated_at"] = datetime.now(timezone.utc).isoformat()
        write(state / CONTROL, control)
        issued = {k: control[k] for k in ("run_id", "ticket") if k in control and cmd != "steer"}
        return control, issued


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("bind", help="Attach existing state without starting work").add_argument("state", type=Path)
    commands.add_parser("status", help="Read campaign state without taking ownership")
    commands.add_parser("pause", help="Revoke local ownership before stopping host automation")
    commands.add_parser("check", help="Check the current ADL_RUN_ID")
    commands.add_parser("steer", help="Save a preference").add_argument("preference")
    for name in ("start", "resume", "wake"):
        claim = commands.add_parser(name, help=f"{name.title()} and claim an eligible campaign")
        claim.add_argument("--owner", default=os.getenv("CODEX_THREAD_ID", "local session"))
        if name == "wake":
            claim.add_argument("ticket")
            claim.add_argument("--watch", action="store_true", help="Wait for new evidence or the deadline")
    for name in ("wait", "block", "complete"):
        release = commands.add_parser(name, help=f"{name.title()} and release ownership")
        release.add_argument("--reason", required=True)
        if name == "wait":
            release.add_argument("--until", required=True, help="ISO 8601 timestamp with timezone")
        if name == "complete":
            release.add_argument("--early", action="store_true")
    args = parser.parse_args()
    try:
        state = bind(args.state) if args.command == "bind" else active()
        issued = {}
        if args.command in ("status", "bind"):
            control = read(state / CONTROL, {})
        else:
            while True:
                control, issued = transition(state, args)
                if not (getattr(args, "watch", False) and control["status"] == "waiting"):
                    break
                time.sleep(5)
        print(json.dumps({**view(state, control), **issued}))
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
