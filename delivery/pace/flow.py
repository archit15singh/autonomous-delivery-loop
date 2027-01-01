"""Select fresh local evidence and feed the existing serial worker."""
import argparse
from datetime import datetime, timezone
import json
import subprocess
import sys
from pathlib import Path

from delivery.adl_worker import target
from delivery.campaign import active, owner_guard
from delivery.revisions import FULL_REVISION
from delivery.upstream_brief import build, load, version
from .batch import submit

STATES = ("changes_requested", "implementation", "qualified", "ci_failed", "refresh")


def shortlist(data, brief, activity=None):
    """Rank for investigation only. Never infer permission to edit or publish."""
    if brief["warnings"] or brief["unfinished"]:
        return []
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
        if (not repo or repo == repos.get(current) or item["owner"] != "contributor"
                or item.get("held") or item["state"] not in STATES
                or item.get("feedback_status") or key in brief["decisions"]
                or "workflow_approval" in item.get("gates", [])):
            continue
        if key.startswith("https:") and "gates" not in item:
            continue
        rows.append(dict(repo=repo, item=key, state=item["state"], evidence=brief["versions"][key],
                         head=item.get("head"), context=(item.get("context") or "")[:180],
                         feedback=item.get("feedback", [])[-2:]))
    for repo, delta in (activity or {}).items():
        for issue in delta.get("recent", [delta.get("issues") or {}]):
            if (repo == repos.get(current) or issue.get("state") != "OPEN"
                    or issue.get("assignees", {}).get("totalCount") != 0
                    or issue.get("closedByPullRequestsReferences", {}).get("totalCount", 0)
                    or not issue.get("url", "").startswith(f"https://github.com/{repo}/issues/")):
                continue
            labels = [label["name"] for label in issue.get("labels", {}).get("nodes", [])]
            rows.append(dict(repo=repo, item=issue["url"], state="screen", evidence=version(issue),
                             context=issue["title"][:180], labels=labels))
    result = []
    for row in rows:
        repo = row["repo"]
        coverage = data.get("coverage", {}).get(repo, {})
        profile = data.get("portfolio", {}).get("repositories", {}).get(repo, {})
        if (repo not in brief["scope"] or coverage.get("publication_gate")
                or coverage.get("next_owner") != "ADL"
                or profile.get("lane") != "discovery"
                or {repo.lower(), repo.split("/")[0].lower(), row["item"].lower()} & set(brief["holds"])):
            continue
        if row["state"] == "screen" and (coverage.get("open_prs") or coverage.get("verified_window_merges")
                or repo in brief.get("portfolio", {}).get("cooldown", [])):
            continue
        if row["state"] != "screen":
            row["next_action"] = str(coverage.get("next_action", ""))[:200]
        row["reviewed_merges"] = history.get(repo, {}).get("reviewed_merges", 0)
        result.append(row)
    return sorted(result, key=lambda r: (r["state"] not in STATES[:3],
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
    if args.action == "team":
        from .team import plan
        from delivery.run_state import record
        with owner_guard(state) as control:
            data = load(state)
            brief = build(data, datetime.now(timezone.utc))
            pace = state / "pace"
            source = pace / "leads.json"
            snapshot = json.loads(source.read_text()) if source.exists() else {}
            fresh = (snapshot.get("claim") == control["claimed_at"] and
                     0 <= (datetime.now(timezone.utc) - datetime.fromisoformat(snapshot["at"])).total_seconds() < 3600)
            retired = pace / "reviewed-leads.json"
            done = set(json.loads(retired.read_text())) if retired.exists() else set()
            if args.slots < 1:
                raise ValueError("Provide a positive free slot count")
            if args.done:
                if any(len(key) != 20 or set(key) - set("0123456789abcdef") for key in args.done):
                    raise ValueError("Use discovery evidence keys")
                done.update(args.done)
                record(retired, sorted(done))
            rows = plan(data, brief, pace / "jobs", shortlist(data, brief), args.slots * 2,
                        args.busy, snapshot["repos"] if fresh else {}, done)
            print(json.dumps(dict(claimed_at=control["claimed_at"], observed_at=brief["observed_at"],
                                  warnings=brief["warnings"], unfinished=brief["unfinished"],
                                  refresh_intake=not fresh, assignments=rows[:args.slots],
                                  standby=rows[args.slots:])))
        return
    if args.action == "patch":
        print(json.dumps(stage(state, args, sys.stdin.read().strip())))
        return
    data = load(state)
    brief = build(data, datetime.now(timezone.utc))
    rows = shortlist(data, brief)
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
                          pending=brief["last"], candidates=rows[:5], count=len(rows),
                          latest=[p.name for p in done[:5]],
                          queued=sorted(p.name for p in jobs.iterdir()
                                        if p.suffix in {".ready", ".reserve", ".running", ".failed"}),
                          portfolio=portfolio)))


if __name__ == "__main__":
    main()
