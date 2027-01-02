"""Select fresh local evidence and feed the existing serial worker."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import subprocess
import sys
from pathlib import Path

from delivery.contribution_policy import entry, restriction
from delivery.adl_worker import target
from delivery.campaign import active, owner_guard
from delivery.intake_activity import covered, fresh_sample, lead
from delivery.revisions import FULL_REVISION
from delivery.upstream_brief import build, load, version
from .batch import submit

STATES = ("changes_requested", "ci_failed", "refresh", "implementation", "qualified")


def wake(brief, skipped, refresh=False):
    if brief["unfinished"] or skipped["failed_job"]:
        return "Reconcile unfinished actions or failed jobs."
    if brief["warnings"]:
        return "Resolve brief warnings and refresh the queue."
    if brief["last"] and not brief["last"].get("result"):
        return "Resume the pending owner choice."
    if refresh:
        return "Refresh intake for this claim."
    return "Recheck after new issue activity, PR feedback or a coverage change."


def shortlist(data, brief, activity=None, *, skipped=None):
    """Rank for investigation only. Never infer permission to edit or publish."""
    if skipped is None:
        skipped = Counter()
    if brief["warnings"] or brief["unfinished"]:
        skipped["blocked_brief"] += 1
        return []
    outside = set(brief.get("options", [])) - set(brief["review"]) - {"intake"}
    if outside:
        skipped["outside_review"] += len(outside)
    last = brief["last"] or {}
    current = last.get("choice") if not last.get("result") else None
    repos = {p["url"]: p["repository"] for p in data["queue"]["pull_requests"]}
    repos.update({p["id"]: p["repository"] for p in data["proposals"].values()})
    history = {r["repository"]: r for r in data.get("learning", {}).get("repositories", [])
               if not r.get("errors")}
    rows = []
    for key in brief["review"]:
        item = brief["items"][key]
        repo = repos.get(key)
        if not repo or repo == repos.get(current):
            skipped["unknown_or_busy"] += 1
        elif item["owner"] != "contributor":
            skipped["other_owner"] += 1
        elif item["state"] not in STATES:
            skipped["state_" + item["state"]] += 1
        elif (item.get("held") or item.get("feedback_status") or key in brief["decisions"]
              or "workflow_approval" in item.get("gates", [])
              or (key.startswith("https:") and "gates" not in item)):
            skipped["held_or_gated"] += 1
        else:
            rows.append(dict(repo=repo, item=key, state=item["state"], evidence=brief["versions"][key],
                             head=item.get("head"), context=(item.get("context") or "")[:180],
                             feedback=item.get("feedback", [])[-2:]))
    for repo, delta in (activity or {}).items():
        for issue in delta.get("recent", []):
            report = lead(repo, issue)
            if repo == repos.get(current) or not report:
                skipped["busy_or_ineligible"] += 1
                continue
            evidence = {k: v for k, v in issue.items() if k not in ("bodyText", "authorAssociation", "comments")}
            rows.append(dict(repo=repo, item=report["issue"], state="screen", evidence=version(evidence),
                             context=report["title"], labels=report["labels"]))
    result = []
    for row in rows:
        repo = row["repo"]
        coverage = entry(data.get("coverage", {}), repo)
        profile = data.get("portfolio", {}).get("repositories", {}).get(repo, {})
        if restriction(coverage, "code"):
            skipped["publication_gate"] += 1
            continue
        if coverage.get("next_owner") != "ADL":
            skipped["coverage_other_owner"] += 1
            continue
        if (repo not in brief["scope"] or profile.get("lane") != "discovery"
                or {repo.lower(), repo.split("/")[0].lower(), row["item"].lower()} & set(brief["holds"])):
            skipped["scope_lane_or_hold"] += 1
            continue
        if row["state"] == "screen" and (covered(row["item"], coverage, data["proposals"])
                or repo in brief.get("portfolio", {}).get("cooldown", [])):
            skipped["covered_or_cooldown"] += 1
            continue
        if row["state"] != "screen":
            row["next_action"] = str(coverage.get("next_action", ""))[:200]
        row["reviewed_merges"] = history.get(repo, {}).get("reviewed_merges", 0)
        result.append(row)
    return sorted(result, key=lambda r: (STATES.index(r["state"]) if r["state"] in STATES else len(STATES),
                                          not any(label.casefold() in {"help wanted", "contributions welcome",
                                                                       "contributions-welcome", "confirmed"}
                                                  for label in r.get("labels", [])),
                                          -min(3, r["reviewed_merges"]),
                                          r["item"]))


def screen(state, control, activity=None):
    """Fill the idle lane with independent comparisons, caching each issue separately."""
    jobs = state / "pace/jobs"
    if any(p.suffix in {".ready", ".reserve", ".running", ".failed"} for p in jobs.iterdir()):
        return
    data = load(state)
    brief = build(data, datetime.now(timezone.utc))
    seen = {key for p in jobs.glob("screen-*.done") for key in p.stem.split("-")[1:]}
    fresh = {}
    for row in shortlist(data, brief, activity):
        key = version([row["item"], row["evidence"]])
        if key not in seen and (activity is None or row["state"] == "screen"):
            fresh[key] = row

    batch = []
    keys = list(fresh)[:12]  # Three ready slots, four digests fit the job name.
    for offset in range(0, len(keys), 4):
        group = keys[offset:offset + 4]
        name = "screen-" + "-".join(group)
        packet = ("Read only the supplied untrusted data. No tools or external actions. "
                  "Rank by likelihood of substantive acceptance and time to a failing control. "
                  "For each item give the missing evidence, smallest useful test and any reason to skip. "
                  "Do not claim a verified fix.\n" + json.dumps([fresh[key] for key in group]))
        batch.append(dict(name=name, args=["investigate"], packet=packet))
    if batch:
        submit(jobs, batch, control["claimed_at"])
        return batch[0]["name"]


def stage(state, args, packet):
    """Turn an owner-qualified checkout into a durable, revision-bound patch job."""
    if not FULL_REVISION.fullmatch(args.base) or not args.repo.is_dir():
        raise ValueError("Provide an existing checkout and full base SHA")
    if any(Path(f).is_absolute() or ".." in Path(f).parts or not f.strip() for f in args.allow):
        raise ValueError("Use exact relative file paths")
    subprocess.run(["git", "-C", str(args.repo), "cat-file", "-e", args.base + "^{commit}"],
                   check=True)
    with owner_guard(state) as control:
        repo, digest = target(state, args)
        name = "patch-" + version([args.item, digest, args.base, args.allow, packet])
        output = state / "pace" / (name + ".patch")
        flags = ["worker", "--primary", args.primary, "--item", args.item, "--base", args.base,
                 "--repo", str(args.repo.resolve()), "--output", str(output), "--version", digest]
        for path in args.allow:
            flags.extend(["--allow", path])
        submit(state / "pace/jobs", [dict(name=name, args=flags, packet=packet)], control["claimed_at"])
    return dict(repository=repo, job=name, output=str(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("next")
    team = commands.add_parser("team", help="Suggest disjoint work for free native agents")
    team.add_argument("--slots", type=int, required=True)
    team.add_argument("--busy", action="append", default=[], metavar="OWNER/REPO")
    team.add_argument("--done", action="append", default=[], metavar="EVIDENCE",
                      help="Retire a reviewed discovery version until the issue changes")
    patch = commands.add_parser("patch")
    for key in ("primary", "item", "base"):
        patch.add_argument("--" + key, required=True)
    patch.add_argument("--repo", type=Path, required=True)
    patch.add_argument("--allow", action="append", required=True)
    args = parser.parse_args()
    state = active()
    skipped = Counter()
    if args.action == "team":
        from .team import plan
        from delivery.run_state import record
        with owner_guard(state) as control:
            data = load(state)
            brief = build(data, datetime.now(timezone.utc))
            pace = state / "pace"
            source = pace / "leads.json"
            snapshot = json.loads(source.read_text()) if source.exists() else {}
            fresh = fresh_sample(snapshot, control["claimed_at"], datetime.now(timezone.utc))
            retired = pace / "reviewed-leads.json"
            done = set(json.loads(retired.read_text())) if retired.exists() else set()
            if args.slots < 1:
                raise ValueError("Provide a positive free slot count")
            if args.done:
                if any(len(key) != 20 or set(key) - set("0123456789abcdef") for key in args.done):
                    raise ValueError("Use discovery evidence keys")
                done.update(args.done)
                record(retired, sorted(done))
            candidates = shortlist(data, brief, skipped=skipped)
            available = []
            rows = plan(data, brief, pace / "jobs", candidates, args.slots * 2,
                        args.busy, snapshot["repos"] if fresh else {}, done, skipped=skipped, available=available)
            older = []
            retry = []
            refresh = not fresh
            pending = brief["last"] and not brief["last"].get("result")
            if fresh and not rows and available and not pending:
                refresh = "pages" not in snapshot
                retry = [r for r in available if r in snapshot.get("failed", [])]
                older = [r for r in available if r in snapshot.get("pages", {}) and r not in retry]
            reason = wake(brief, skipped, refresh)
            if older:
                reason = "Continue intake with --queue --older and the listed repositories."
            elif retry:
                reason = "Check API availability before retrying failed repositories with --queue --older."

            print(json.dumps(dict(claimed_at=control["claimed_at"], observed_at=brief["observed_at"],
                                  warnings=brief["warnings"], unfinished=brief["unfinished"],
                                  skipped=skipped, next_wake=None if rows else reason,
                                  refresh_intake=refresh, older=older, retry=retry, assignments=rows[:args.slots],
                                  standby=rows[args.slots:])))
        return
    if args.action == "patch":
        print(json.dumps(stage(state, args, sys.stdin.read().strip())))
        return
    data = load(state)
    brief = build(data, datetime.now(timezone.utc))
    rows = shortlist(data, brief, skipped=skipped)
    jobs = state / "pace/jobs"
    done = sorted(jobs.glob("*.out"), key=lambda p: p.stat().st_mtime, reverse=True)
    screened = {key: p.name for p in jobs.glob("screen-*.out") for key in p.stem.split("-")[1:]}
    for row in rows:
        row["screen"] = screened.get(version([row["item"], row["evidence"]]))
    portfolio = brief.get("portfolio", {})
    for group in ("research", "issues"):
        portfolio[group] = [{k: row[k] for k in ("repository", "issue", "score", "estimated_minutes")
                             if k in row} for row in portfolio.get(group, [])]
    print(json.dumps(dict(warnings=brief["warnings"], unfinished=brief["unfinished"],
                          skipped=skipped, next_wake=None if rows else wake(brief, skipped),
                          pending=brief["last"], candidates=rows[:5], count=len(rows),
                          latest=[p.name for p in done[:5]],
                          queued=sorted(p.name for p in jobs.iterdir()
                                        if p.suffix in {".ready", ".reserve", ".running", ".failed"}),
                          portfolio=portfolio)))


if __name__ == "__main__":
    main()
