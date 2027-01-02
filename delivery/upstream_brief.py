"""Read-only campaign context and one local Codex pass checkpoint. No dispatch."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import fcntl
from hashlib import sha256
import json
import re
from pathlib import Path
from shutil import disk_usage

from .portfolio import CONFIG, intake, tier_sizes
from .upstream_holds import STANDING_PR_HOLD, hold_keys
from .upstream_next import project, read, select_next, write
from .upstream_receipts import RECEIPT_FILE, unfinished_attempt

PASS = "agent-pass.json"


def commands(command):
    brief = command("brief", "Local read. Summarize campaign evidence and pending work as JSON.")
    brief.add_argument("--review-history", action="store_true", help="List recorded review findings and updates")
    brief.add_argument("--since", type=Path, help="Previous brief JSON instead of acknowledged versions")
    note = command("note", "Local write under lock. Save intent or result and log cleanup on results. "
                   "Use --dry-run for a read-only preview.")
    note.add_argument("choice", help="Eligible ID, intake or wait")
    note.add_argument("--snapshot", type=Path, required=True, metavar="FILE",
                      help="Path to a saved brief JSON file. Refresh after recording intent.")
    note.add_argument("--dry-run", action="store_true", help="Compare choices without a checkpoint write")
    note.add_argument("--stage", choices=("discovery", "implementation", "verification", "publication", "follow-up", "wait"))
    note.add_argument("--reason", required=True)
    note.add_argument("--wake", required=True)
    note.add_argument("--review-file", type=Path, help="JSON array of findings for this PR result")
    note.add_argument("--result", help="Observed result or evidence reference. Omit to record intent.")
    note.add_argument("--cleanup", help="With --result, report scratch removed and space recovered or why none was eligible")
    note.add_argument("--try-next", help="One change to test on the next relevant pass")
    note.add_argument("--verdict", choices=("helped", "drop"), help="Assess the open experiment using --result")
    note.add_argument("--handled", action="append", default=[], help="Reviewed item ID, repeatable")


def version(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:20]


def load(state):
    names = ["focus", "queue", "queue-scan-health", "next-steps", "proposals",
             "next-step-deferrals", "engagement-holds", "merge-paths", "upstream-events"]
    data = {name: read(state / (name + ".json"), None) for name in names}
    data["managed"] = (state / "campaign.json").exists()
    if (state / CONFIG).exists():
        data["learning"] = read(state / "merged-learning.json", {})
        data["portfolio"] = read(state / CONFIG, {})
    data["coverage"] = read(state / "coverage.json", {})
    auth = state / "authorization.md"
    data["authorization"] = auth.read_text().strip() if auth.exists() else None
    data["receipts"] = read(state / RECEIPT_FILE, {})
    data["outreach"] = read(state / "outreach-receipts.json", [])
    data["free_bytes"] = disk_usage(state).free
    data["pass"] = read(state / PASS, {})
    return data


def scan_warnings(data, now, start, cutoff, scope):
    health = data["queue-scan-health"] or {}
    board, focus = data["queue"], data["focus"]
    observed = board["observed_at"]
    scanned = datetime.fromisoformat(observed)
    warnings = []
    if (health.get("phase") != "complete" or health.get("exit") != 0 or health.get("board") != "fresh"
            or not health.get("at") or datetime.fromisoformat(health["at"]) < scanned
            or not timedelta() <= now - scanned <= timedelta(hours=1)):
        warnings.append("Stale or incomplete queue-scan-health.json")
    if not start <= now < cutoff:
        warnings.append("Outside campaign window")
    for key in ("engagement-holds", "next-step-deferrals", "proposals", "next-steps"):
        if data[key] is None:
            warnings.append("Missing " + key + ".json")
    if not data["authorization"]:
        warnings.append("Missing authorization.md")
    queued = board.get("focus", focus)
    if (any(queued.get(k) != focus.get(k) for k in ("started_at", "review_at", "author"))
            or [r["repository"] for r in queued["repositories"]] != scope):
        warnings.append("Queue and focus.json disagree")
    return warnings


def feedback_links(path):
    links = []
    for item in path.get("feedback", []):
        link = dict(url=item["url"], by=item.get("participant"), kind=item.get("kind"), at=item.get("at"))
        if link["by"] != "bot":
            link["excerpt"] = (item.get("body") or item.get("state") or "")[:160]
        links.append(link)
    return links


def describe(step, rows, paths, matched, verified, previous=None):
    key = step["id"]
    summary = {"state": step["state"], "owner": step["owner"]}
    if step["kind"] == "proposal":
        summary.update(revision=step["history"][-1]["at"], issue=step.get("issue"))
        facts = [step.get("pr"), step["history"][-1]]
    else:
        row, path = rows[key], paths.get(key, {})
        summary.update(head=step["head"], base=step.get("base"), signal=step["signal"],
                       decision=row.get("review", {}).get("decision"), ci=row.get("ci_action"))
        facts = [step.get("base"), step["evidence"], row.get("ci_action"),
                 step.get("merge_commit"), row.get("review", {}).get("decision")]
        if row["state"] == "OPEN":
            current = (matched and path.get("evidence_current") and path.get("head") == step["head"]
                       and path.get("base_tip") == step.get("base"))
            if current and verified:
                summary["gates"] = path["gates"]
            else:
                summary["feedback_status"] = "unverified"
            feedback = {f["url"]: version(f) for f in path.get("feedback", [])}
            facts.extend([feedback, sorted(path.get("gates", [])) if current else None])
            if feedback:
                summary["feedback"] = feedback_links(path)
    if step["owner"] == "blocked":
        summary["blocked"] = step["next"][:150]
        facts.append(step["next"])
    def fingerprint(tier=None):
        return version([step["state"], step["owner"], step.get("signal"), tier,
                        step.get("head"), step.get("issue"), facts])

    digest = fingerprint()
    # Reuse an acknowledged pre-upgrade hash only if every non-ranking fact still matches.
    if previous and previous != digest and step["kind"] == "pull_request" and previous in {
            fingerprint(tier) for tier in ("active", "backburner", "abandoned", "terminal", "held")}:
        digest = previous
    if step["runnable"]:
        summary["context"] = (rows[key].get("title") if key in rows
                              else step["history"][-1]["evidence"][:180])
    return summary, digest


def build(data, now, since=None):
    focus, board = data["focus"], data["queue"]
    if not focus or not board or not focus.get("repositories"):
        raise ValueError("Need focus.json and queue.json")
    start, cutoff = (datetime.fromisoformat(focus[k]) for k in ("started_at", "review_at"))
    scope = [entry["repository"] for entry in focus["repositories"]]
    campaign = version([focus.get("author"), focus["started_at"], sorted(scope)])
    checkpoint = data["pass"]
    if since is not None and (not isinstance(since, dict) or "versions" not in since):
        raise ValueError("Expected a previous brief")
    for snapshot in (checkpoint, since):
        if snapshot and snapshot["campaign"] != campaign:
            raise ValueError("Different campaign snapshot")
    prior = since if since is not None else checkpoint
    known = prior.get("versions", {})
    acknowledged = checkpoint.get("handled", {})
    observed = board["observed_at"]
    warnings = scan_warnings(data, now, start, cutoff, scope)
    cached_merges = None if warnings else data["queue-scan-health"].get("cached_merges")
    holds = hold_keys(data["engagement-holds"] or []) | {STANDING_PR_HOLD.casefold()}
    managed = data.get("managed", False)
    report = project({**board, "focus": focus}, data["proposals"] or {}, data["next-steps"] or {},
                     now.isoformat(), holds, data["next-step-deferrals"], managed=managed)
    legacy = None if managed else select_next(report)
    events = data["upstream-events"] or {}
    unfinished = [dict(id=r["decision"]["id"], action=r["decision"]["action"])
                  for r in data["receipts"].values()
                  if unfinished_attempt(r)]
    unfinished.extend({"id": url, "action": "outreach"}
                      for receipt in data.get("outreach", []) if receipt["state"] == "pending_confirmation"
                      for url in receipt["batch"]["pull_requests"])
    unfinished.extend({"event": k} for k, r in events.items() if r.get("interruption") and not r.get("result"))
    today = "intake:" + now.astimezone(cutoff.tzinfo).date().isoformat()
    last = checkpoint.get("last")
    pending = last if last and not last.get("result") else None
    # Optional feedback can fail independently of queue-based local investigation.
    available = not warnings and not pending and not unfinished
    merge = data["merge-paths"] or {}
    matched = merge.get("queue_observed_at") == observed
    if not matched or merge.get("discovery_error") or merge.get("errors"):
        warnings.append("Missing, partial or stale merge-paths.json. Verify feedback separately.")
    paths = {p["url"]: p for p in merge.get("pull_requests", [])}
    rows = {p["url"]: p for p in board["pull_requests"]}
    items, versions, options = {}, {}, []
    for key in sorted(paths.keys() - rows.keys()):
        if paths[key]["repository"].casefold() in {repo.casefold() for repo in scope}:
            items[key] = {"state": "untracked", "owner": "monitor", "head": paths[key]["head"]}
            items[key]["feedback"] = feedback_links(paths[key])
            versions[key] = version([items[key], paths[key].get("feedback", [])])
    waits = Counter()
    for step in sorted(report["items"], key=lambda s: s["id"]):
        key = step["id"]
        summary, versions[key] = describe(step, rows, paths, matched, not warnings, known.get(key))
        repo = step["repository"].casefold()
        if step.get("tier") == "held" or {key.casefold(), repo, repo.split("/")[0]} & holds:
            summary["held"] = True
            versions[key] = version([versions[key], "held"])
        elif available and (step["runnable"] or (
                managed and step["kind"] == "pull_request" and step["owner"] in {"maintainer", "github", "user"}
                and summary.get("feedback") and acknowledged.get(key) != versions[key])):
            # Permit local review of unacknowledged feedback even on a waiting PR.
            options.append(key)
        if step["kind"] == "pull_request" and rows[key]["state"] == "OPEN":
            waits[step["owner"]] += 1
        if step["state"] not in {"published", "dropped", "merged", "closed"} or (
                prior and known.get(key) != versions[key]):
            items[key] = summary
    changed = sorted(k for k in versions if prior and known.get(k) != versions[k])
    intake_due = not events.get(today, {}).get("result") and checkpoint.get("intake") != today
    # A daily reminder is useful for the wake/early-audit checks. Discovery itself
    # can be chosen repeatedly when new evidence or another lead warrants it.
    if available and (managed or intake_due):
        options.append("intake")
    priority = {}
    if "portfolio" in data:
        queues, due = intake(focus, data["coverage"], holds, data["portfolio"], board, merge,
                             data.get("learning", {}), checkpoint)
        priority["portfolio"] = {
            "version": version(queues), "next_opening": due,
            "cooldown": [r["repository"] for r in queues.get("cooldown", [])],
            "counts": {k: len(v) for k, v in queues.items()},
            "issues": queues["autonomous"][:5] if "intake" in options else [],
            "research": queues["discovery"][:5] if "intake" in options else [],
        }
        if "tier_sizes" in data["portfolio"]:
            priority["portfolio"]["tier_sizes"] = tier_sizes(data["portfolio"]["tier_sizes"], len(scope))
    return {
        **priority,
        "scan_cached_merges": cached_merges,
        "objective": "Advance meaningful verified upstream merges. Local investigation only.",
        "warnings": warnings, "last": last, "unfinished": unfinished, "changed": changed,
        "campaign": campaign, "scope": scope, "cutoff": focus["review_at"], "observed_at": observed,
        "authorization": data["authorization"], "holds": sorted(holds), "intake": today if intake_due else None,
        "intake_day": today,
        "decisions": sorted(k for k, item in items.items() if not item.get("held")
                            and (item["state"] == "author_signoff" or "author_signoff" in item.get("gates", []))),
        "awaiting_observation": sorted({item["pr"] for item in (data["proposals"] or {}).values()
                                        if item["state"] == "published" and item.get("pr")
                                        and item["repository"] in scope and item["pr"] not in rows}),
        "ready_for_recheck": sorted(k for k, item in items.items() if item["state"] == "ready"
                                    and item["owner"] == "user" and not item.get("held")),
        "legacy_choice": legacy and legacy["id"], "options": options, "open_pr_owners": dict(waits),
        "review_lessons": list(dict.fromkeys(
            row["lesson"] for row in reversed(checkpoint.get("review_history", []))))[:5],
        "experiment": checkpoint.get("experiment"), "lessons": checkpoint.get("lessons", []),
        "reflect": "Test the experiment when relevant. Report --verdict with evidence in --result. "
                   "If an outcome suggests a better approach, propose one --try-next. Lessons are advisory.",
        "free_bytes": data["free_bytes"],
        "before_result": "Preserve evidence, check active jobs, clean completed campaign scratch and report --cleanup.",
        "review": sorted(k for k in items if (k in options or k in changed or "feedback" in items[k])
                         and acknowledged.get(k) != versions[k]),
        "absent": sorted(known.keys() - versions.keys()), "checkpoint": version(checkpoint),
        "items": items, "versions": versions, "baseline": not prior,
    }


def review_rows(path, choice, data, at):
    """Record operator-verified evidence without changing GitHub or closing work."""
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected review findings for a GitHub PR")
    heads = {r["url"]: r.get("head") for r in data["queue"]["pull_requests"]}
    fields = {"comment", "reviewed", "fix", "cause", "test", "ci", "lesson"}
    for row in rows:
        if (not isinstance(row, dict) or not fields <= row.keys()
                or row.keys() - fields - {"reply", "status", "evidence"}
                or not all(isinstance(v, str) and v.strip() for v in row.values())):
            raise ValueError("Incomplete or unknown review fields")
        pr = row["comment"].partition("#")[0]
        known = False
        if choice == "wait":
            last = data["pass"].get("last") or {}
            known = any(all(old[k] == row[k] for k in ("comment", "reviewed", "fix", "cause"))
                        for old in data["pass"].get("review_history", []))
            if not known and not (last.get("choice") == pr and last.get("result")):
                raise ValueError("Only update known findings while waiting")
        elif pr != choice:
            raise ValueError("Comment belongs to a different PR")
        link = re.compile(re.escape(pr) + r"#(?:discussion_r|issuecomment-|pullrequestreview-)[1-9]\d*")
        status = row.get("status", "pending")
        if (not all(link.fullmatch(row[k]) for k in ("comment", "reply", "evidence") if k in row)
                or not all(re.fullmatch("[0-9a-f]{40}", row[k]) for k in ("reviewed", "fix"))
                or row["reviewed"] == row["fix"]
                or (row["fix"] != heads.get(pr) and not (known and status != "pending"))
                or status not in ("pending", "approved", "resolved", "changes_requested")
                or (status != "pending" and "evidence" not in row)
                or (status in ("approved", "changes_requested") and "#pullrequestreview-" not in row["evidence"])):
            raise ValueError("Check review links, observed fix revision and decision evidence")
        yield dict(row, pr=pr, at=at, status=status)


def run(args):
    if args.command == "brief":
        if args.review_history:
            return read(args.state / PASS, {}).get("review_history", [])
        since = json.loads(args.since.read_text()) if args.since else None
        return build(load(args.state), datetime.now(timezone.utc), since)

    snapshot = json.loads(args.snapshot.read_text())
    if not isinstance(snapshot, dict) or not {"items", "versions", "checkpoint"} <= snapshot.keys():
        raise ValueError("Expected a saved brief")
    if not args.reason.strip() or not args.wake.strip() or (args.result is not None and not args.result.strip()):
        raise ValueError("Provide nonempty reason, wake condition and outcome")
    if not args.result and (args.handled or (args.choice == "wait" and not args.dry_run)):
        raise ValueError("Record a result before waiting or acknowledging work")
    if args.result and not (args.cleanup or "").strip():
        raise ValueError("Provide --cleanup with the space reclaimed or why no scratch was eligible")
    if args.cleanup is not None and not args.result:
        raise ValueError("Use --cleanup only with --result")
    if (args.try_next is not None or args.verdict) and not args.result:
        raise ValueError("Learning requires an observed --result")
    if args.try_next is not None and not 1 <= len(args.try_next.strip()) <= 240:
        raise ValueError("Provide a change of 1 to 240 characters")
    if args.dry_run:
        return {"dry_run": True, **prepare_note(args, snapshot)["last"]}
    from .campaign import mutation
    with (args.state / ".next-steps.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        checkpoint = prepare_note(args, snapshot)
        with mutation(args.state, reconcile=bool(args.result and "intent" in checkpoint["last"])):
            if args.result:
                last = checkpoint["last"]
                receipt = dict(at=last["at"], choice=last["choice"], **last["cleanup"])
                intent = last.get("intent")
                if intent:
                    elapsed = datetime.fromisoformat(last["at"]) - datetime.fromisoformat(intent["at"])
                    receipt.update(stage=last.get("stage", intent.get("stage", "unclassified")),
                                   elapsed_s=elapsed.total_seconds())
                with (args.state / "cleanup-receipts.log").open("a") as log:
                    log.write(json.dumps(receipt) + "\n")
            write(args.state / PASS, checkpoint)
        return checkpoint["last"]


def prepare_note(args, snapshot):
    now = datetime.now(timezone.utc)
    data = load(args.state)
    current = build(data, now)
    if any(snapshot[k] != current[k] for k in ("checkpoint", "campaign")):
        raise ValueError("Stale checkpoint or different campaign")
    previous = data["pass"]
    last = previous.get("last")
    if last and not last.get("result"):
        if args.choice != last["choice"] or not args.result:
            raise ValueError("Resolve pending intent first")
        if args.choice in args.handled and last["version"] != snapshot["versions"].get(args.choice):
            raise ValueError("Evidence changed during investigation. Record the result without --handled.")
    elif args.choice != "wait":
        if (any(snapshot[k] != current[k] for k in ("authorization", "cutoff", "holds"))
                or args.choice not in current["options"] or args.choice not in snapshot["options"]
                or snapshot["versions"].get(args.choice) != current["versions"].get(args.choice)
                or (args.choice == "intake" and (snapshot.get("intake_day") != current["intake_day"]
                    or snapshot.get("portfolio") != current.get("portfolio")))):
            raise ValueError("Choice unavailable or stale")
    # Establish a baseline once. Never advance an unseen change on a later wait.
    versions = previous.get("versions", dict(snapshot["versions"]))
    handled = previous.get("handled", {})
    if not previous:
        for key in snapshot["changed"]:
            versions.pop(key, None)
    for key in args.handled:
        if key not in snapshot["items"]:
            raise ValueError("Unknown item in snapshot")
        handled[key] = versions[key] = snapshot["versions"][key]
    record = {"choice": args.choice, "at": now.isoformat(), "reason": args.reason, "wake": args.wake,
              "result": args.result, "legacy_choice": snapshot["legacy_choice"],
              "observed_at": snapshot["observed_at"], "version": snapshot["versions"].get(args.choice)}
    if getattr(args, "stage", None):
        record["stage"] = args.stage
    if not args.result and (head := current["items"].get(args.choice, {}).get("head")):
        record["head"] = head
    if last and not last.get("result"):
        record["intent"] = last
    if args.result:
        record["cleanup"] = dict(report=args.cleanup.strip(), snapshot_free_bytes=snapshot.get("free_bytes"),
                                 free_bytes=current["free_bytes"])
    if args.review_file:
        if not args.result:
            raise ValueError("Review evidence requires a result")
        findings = list(review_rows(args.review_file, args.choice, data, record["at"]))
        previous.setdefault("review_history", []).extend(findings)
        record["review_count"] = len(findings)
    if args.verdict:
        trial = previous.pop("experiment", None)
        if not trial or trial != snapshot.get("experiment"):
            raise ValueError("Review the current experiment in a fresh brief first")
        record["verdict"] = args.verdict
        record["tested"] = trial["change"]
        if args.verdict == "helped":
            lesson = dict(change=trial["change"], choice=args.choice, evidence=args.result[:240])
            others = [x for x in previous.get("lessons", []) if x["change"] != trial["change"]]
            previous["lessons"] = [lesson, *others[:2]]
    if args.try_next:
        if previous.get("experiment"):
            raise ValueError("Assess the open experiment with --verdict before replacing it")
        record["try_next"] = args.try_next.strip()
        previous["experiment"] = dict(change=record["try_next"], choice=args.choice, evidence=args.result[:240])
    if args.choice == "intake":
        record["day"] = record.get("intent", {}).get("day", snapshot["intake_day"])
        if args.result:
            previous["intake"] = record["day"]
    previous.update(campaign=current["campaign"], versions=versions, handled=handled, last=record)
    return previous


def compact(snapshot, requested=()):
    """Display a saved brief without changing the evidence used by note."""
    items = snapshot["items"]
    last = (snapshot.get("last") or {}).get("choice")
    keep = set(requested)
    if last in items:
        keep.add(last)
    result = {k: v for k, v in snapshot.items() if k not in ("items", "versions", "scope")}
    result.update(scope_count=len(snapshot["scope"]), scope_version=version(snapshot["scope"]),
                  item_count=len(items), items={k: items[k] for k in sorted(keep)})
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Show a compact view of a full saved ADL brief.")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("ids", nargs="*", help="Include details for these item IDs")
    args = parser.parse_args()
    try:
        print(json.dumps(compact(json.loads(args.snapshot.read_text()), args.ids), separators=(",", ":")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(f"Cannot display brief or requested item: {exc}")
