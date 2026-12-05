"""Interpret comparable readiness receipts for the same head and baseline."""

from datetime import datetime

from .revisions import FULL_REVISION


def readiness_verified(run, base):
    outcome = run["outcome"]
    return outcome.get("readiness") == "verified" and (
        "browser" not in outcome or (
            outcome["browser"] == "verified" and bool(FULL_REVISION.fullmatch(base or ""))
            and run.get("provenance", {}).get("browser_base") == base
        )
    )


def replay_status(attempts, head, base, *, cutoff=None):
    runs = [run for run in attempts if "readiness" in run["outcome"] and run.get("finished_at")
            and (cutoff is None or datetime.fromisoformat(run["finished_at"]) <= cutoff)]
    same_head = [run for run in runs if run["head"] == head]
    exact = [run for run in same_head if base and run.get("base") == base]
    latest = max(exact or same_head or runs,
                 key=lambda run: (datetime.fromisoformat(run["finished_at"]),
                                  not readiness_verified(run, base)), default=None)
    if not latest:
        return "unindexed", None
    if not same_head:
        return "head_needs_replay", latest
    if not FULL_REVISION.fullmatch(base or ""):
        return "baseline_unknown", latest
    if not exact:
        return "baseline_needs_replay", latest
    return "verified" if readiness_verified(latest, base) else "unverified", latest
