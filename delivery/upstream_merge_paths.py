"""Read received PR feedback and rank observed paths to an upstream merge."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
from pathlib import Path
from subprocess import SubprocessError
from time import sleep

from .responsiveness import response_history
from .github import LOOKUP_ERRORS, PR_URL, gh_json
from .upstream_ci import REPO_AFFILIATION, SERVICE_REVIEWERS, inspect_pr
from .upstream_cutoff import search
from .upstream_holds import STANDING_PR_HOLD, hold_keys
from .upstream_next import read, write
from .upstream_reviewers import pr_discussion


def received_feedback(repo, number, author):
    feedback = []
    for row in pr_discussion(repo, number):
        user = row.get("user") or {}
        login = user.get("login", "")
        state = row.get("state")
        body = row.get("body") or ""
        if login.casefold() == author.casefold() or state == "PENDING" or (not body and not state):
            continue
        association = row.get("author_association")
        bot = (user.get("type") == "Bot" or login.casefold().endswith("[bot]")
               or login.casefold() in SERVICE_REVIEWERS)
        kind = "review" if state else "inline" if "pull_request_review_id" in row else "comment"
        sent = row.get("submitted_at") or row.get("created_at")
        feedback.append({
            "url": row["html_url"], "kind": kind, "author": login, "association": association,
            "participant": "bot" if bot else "maintainer" if association in REPO_AFFILIATION
            else "human" if login else "unknown",
            "state": state, "head": row.get("commit_id"), "body": body,
            "at": row.get("updated_at") or row.get("submitted_at") or row.get("created_at"),
        })
        if sent and sent != feedback[-1]["at"]:
            feedback[-1]["sent_at"] = sent
    return sorted(feedback, key=lambda item: (item["at"] or "", item["url"]), reverse=True)


def merge_gates(row):
    review = row.get("review") or {}
    signal = review.get("action")
    ci = row.get("ci_action", row.get("action"))
    checks = row.get("checks", row.get("signals", []))
    gates = []
    if row.get("draft") or signal == "complete_draft_requirements":
        gates.append("draft")
    if ci == "await_author_signoff" or any(c.get("requires_author_signoff") for c in checks):
        gates.append("author_signoff")
    if signal in {"resolve_conflicts", "check_branch_update"} or review.get("merge_state") in {"DIRTY", "BEHIND"}:
        gates.append("branch_refresh")
    if signal == "inspect_review_feedback" or review.get("decision") == "CHANGES_REQUESTED":
        gates.append("review_feedback")
    if ci == "investigate_failure":
        gates.append("ci_failed")
    if ci == "await_approval" or any(
        c["state"] in {"action_required", "waiting"} and not c.get("requires_author_signoff") for c in checks
    ):
        gates.append("workflow_approval")
    if ci == "wait_for_ci":
        gates.append("ci_pending")
    if review.get("decision") == "REVIEW_REQUIRED":
        gates.append("maintainer_review")
    if not gates:
        gates.append("maintainer_merge" if signal == "await_maintainer_merge" and ci == "checks_passed"
                     else "unverified_gate")
    return gates


def inspect(url, row, observed, step, author, held):
    repo, number = PR_URL.fullmatch(url).groups()
    if row is None or observed is None or (row["head"], row.get("updated_at")) != (
        observed["head"], observed.get("updated_at")
    ):
        observed = inspect_pr(url, repo, int(number), review=True)
        if observed["state"] != "OPEN":
            return None
        # A new snapshot cannot inherit a queued action from a different revision.
        row = observed
        step = {}
    if row.get("ci_action") != observed.get("action") or row.get("review") != observed.get("review"):
        step = {}
    feedback = received_feedback(repo, number, author)
    pr = gh_json("api", f"repos/{repo}/pulls/{number}")
    if pr["state"] != "open" or (pr.get("user") or {}).get("login", "").casefold() != author.casefold():
        return None
    current = (pr["head"]["sha"] == observed["head"]
               and pr["base"]["sha"] == observed.get("base")
               and pr["updated_at"] == observed.get("updated_at")
               and pr["draft"] == observed.get("draft")
               and observed.get("review", {}).get("action") != "lookup_failed")
    return {
        "url": url, "title": pr["title"], "repository": repo, "head": pr["head"]["sha"],
        "base": pr["base"]["sha"], "base_tip": observed.get("review", {}).get("base_tip"),
        "size": {"files": pr.get("changed_files"), "additions": pr.get("additions"),
                 "deletions": pr.get("deletions")},
        "evidence_current": current, "tier": row.get("tier", "untracked"), "held": held,
        "gates": merge_gates(observed) if current else ["refresh_evidence"],
        "checks_passed": current and observed.get("action") == "checks_passed",
        "next_owner": step.get("owner", "monitor") if current and not held else "monitor",
        "next": step.get("next") if current and not held else "Observe under the current policy and evidence.",
        "contributor_runnable": current and not held and step.get("runnable", False),
        "feedback": feedback,
    }


def rank_key(row, baseline):
    gates = row["gates"]
    observe_only = row["held"] or row["tier"] not in {"active", "backburner", "tracked"}
    distance = (0 if gates == ["maintainer_merge"] else 1 if gates == ["maintainer_review"]
                and row["checks_passed"] else 2 if row["contributor_runnable"] else 3)
    size = row.get("size", {})
    files, additions, deletions = (size.get(key) for key in ("files", "additions", "deletions"))
    lines = additions + deletions if isinstance(additions, int) and isinstance(deletions, int) else float("inf")
    response = baseline.get(row["repository"].casefold(), {}).get("median_first_response_days")
    return (not row["evidence_current"], observe_only, distance, len(gates),
            files if isinstance(files, int) else float("inf"), lines,
            response if isinstance(response, (int, float)) else float("inf"), row["url"])


def build_report(state, focus, now):
    author = focus["author"]
    repos = {entry["repository"].casefold(): entry.get("baseline", {}) for entry in focus["repositories"]}
    scope = " ".join("repo:" + repo for repo in repos)
    discovered = {}
    discovery_error = None
    try:
        discovered = {item["html_url"].casefold(): item["html_url"]
                      for item in search(f"is:pr is:open author:{author} {scope}")}
    except LOOKUP_ERRORS as exc:
        discovery_error = str(exc)
    queue = read(state / "queue.json", {})
    rows = {row["url"].casefold(): row for row in queue.get("pull_requests", [])
            if row["state"] == "OPEN" and row["repository"].casefold() in repos}
    observations = {row["url"].casefold(): row for row in read(state / "queue-live-board.json", [])
                    if row["state"] == "OPEN"}
    steps = {row["id"].casefold(): row for row in read(state / "next-steps.json", {}).get("items", [])
             if row["kind"] == "pull_request"}
    holds = hold_keys(read(state / "engagement-holds.json", [])) | {STANDING_PR_HOLD.casefold()}
    targets = {**discovered, **{key: row["url"] for key, row in rows.items()}}
    previous = read(state / "merge-paths.json", {})
    seen = previous.get("feedback_versions", {})
    start = datetime.fromisoformat(focus["started_at"])
    cutoff = datetime.fromisoformat(focus["review_at"])

    def examine(target):
        key, url = target
        try:
            repo = PR_URL.fullmatch(url)[1].casefold()
            held = bool({key, repo, repo.split("/")[0]} & holds) or not start <= now < cutoff
            step = steps.get(key, {})
            if step.get("head") != rows.get(key, {}).get("head"):
                step = {}
            args = (url, rows.get(key), observations.get(key), step, author, held)
            try:
                return inspect(*args), None
            except SubprocessError:
                sleep(2)
                return inspect(*args), None
        except LOOKUP_ERRORS as exc:
            return None, {"url": url, "error": str(exc)}

    complete, errors, feedback_delta = [], [], []
    with ThreadPoolExecutor(max_workers=6) as workers:
        for row, error in workers.map(examine, targets.items()):
            if error:
                errors.append(error)
            if row is None:
                continue
            complete.append(row)
            for item in row["feedback"]:
                version = sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
                within_window = item["at"] and datetime.fromisoformat(item["at"]) >= start
                if version != seen.get(item["url"]) and (previous or within_window):
                    feedback_delta.append({"pr": row["url"], **item})
                seen[item["url"]] = version
    complete.sort(key=lambda row: rank_key(row, repos))
    delta = sorted(feedback_delta, key=lambda row: (row["at"] or "", row["url"]), reverse=True)
    recent = {item["url"]: item for item in previous.get("recent_feedback", previous.get("feedback_delta", []))}
    recent.update((item["url"], item) for item in delta)
    report = {
        "observed_at": now.isoformat(), "targets": len(targets), "queue_observed_at": queue.get("observed_at"),
        "discovery_error": discovery_error, "errors": errors,
        "gate_counts": dict(Counter(gate for row in complete for gate in row["gates"])),
        "feedback_versions": seen,
        "feedback_delta": delta,
        "recent_feedback": sorted(recent.values(), key=lambda row: (row["at"] or "", row["url"]), reverse=True)[:100],
        "pull_requests": complete,
    }

    report["responses"] = response_history(queue, report, previous)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    focus = read(args.state / "focus.json", {})
    if not focus.get("author"):
        return
    with (args.state / ".merge-paths.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Merge paths: refresh already running")
            return
        report = build_report(args.state, focus, datetime.now(timezone.utc))
        write(args.state / "merge-paths.json", report)
    print(f"Merge paths: {len(report['pull_requests'])}/{report['targets']} open PRs, "
          f"{len(report['feedback_delta'])} new or updated feedback records, "
          f"{len(report['errors'])} lookup errors"
          + (", roster search incomplete" if report["discovery_error"] else ""))


if __name__ == "__main__":
    main()
