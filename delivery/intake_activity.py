"""Activity hints for repeat intake with optional claim-bound local screening."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess

from .portfolio import CONFIG, cursor, from_state
from .upstream_holds import hold_keys


def partition(focus, ledger, holds, proposals=None):
    proposals = proposals or {}
    scope = [row["repository"] for row in focus["repositories"]]
    if sorted(scope) != sorted(ledger):
        raise ValueError("Coverage and focus disagree")
    groups = {"represented": [], "recheck": [], "discovery": []}
    for repo in sorted(scope, key=lambda name: cursor(ledger[name])):
        row = ledger[repo]
        records = (proposals.get(key, {}) for key in row["proposals"].split())
        if {repo.casefold(), repo.split("/")[0].casefold()} & holds:
            group = "recheck"
        elif row["open_prs"] or row["verified_window_merges"] or any(
            entry.get("repository") != repo or entry.get("state") not in {"candidate", "dropped"}
            for entry in records
        ):
            group = "represented"
        elif row.get("publication_gate") or row.get("next_owner") != "ADL":
            group = "recheck"
        else:
            group = "discovery"
        groups[group].append(repo)
    return groups


def query(repos):
    fields = []
    for index, repo in enumerate(repos):
        org, name = map(json.dumps, repo.split("/"))
        fields.append(f'r{index}:repository(owner:{org},name:{name})' + """{
          nameWithOwner
          issues(first:1,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{updatedAt url title state assignees(first:1){totalCount}}}
          recent:issues(first:10,states:[OPEN],orderBy:{field:UPDATED_AT,direction:DESC}){
            nodes{updatedAt url title state assignees(first:1){totalCount}
                  closedByPullRequestsReferences(first:1){totalCount} labels(first:8){nodes{name}}}
          }
          pullRequests(first:1,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{updatedAt url}}
        }""")
    return "query {" + " ".join(fields) + "}"


def changes(repos, ledger, response):
    if response.get("errors"):
        raise ValueError("Incomplete activity query")
    result = {}
    for index, repo in enumerate(repos):
        source = response["data"][f"r{index}"]
        if not source or source["nameWithOwner"].casefold() != repo.casefold():
            raise ValueError(f"Missing or renamed repository: {repo}")
        since = cursor(ledger[repo]).replace(microsecond=0)
        result[repo] = {kind: row for kind in ("issues", "pullRequests")
                        for row in source[kind]["nodes"]
                        if datetime.fromisoformat(row["updatedAt"]) >= since}
        if "recent" in source:
            recent = [row for row in source["recent"]["nodes"]
                      if datetime.fromisoformat(row["updatedAt"]) >= since]
            if recent:
                result[repo]["recent"] = recent
    return result


def fetch(repos, ledger):
    activity = {}
    for start in range(0, len(repos), 20):
        batch = repos[start:start + 20]
        raw = subprocess.check_output(["gh", "api", "graphql", "-f", "query=" + query(batch)])
        activity.update(changes(batch, ledger, json.loads(raw)))
    return activity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--queue", action="store_true", help="Queue fresh read-only issue screening under the active claim")
    args = parser.parse_args()
    ledger = json.loads((args.state / "coverage.json").read_text())
    focus = json.loads((args.state / "focus.json").read_text())
    holds = json.loads((args.state / "engagement-holds.json").read_text())
    path = args.state / "proposals.json"
    proposals = json.loads(path.read_text()) if path.exists() else {}
    groups = partition(focus, ledger, hold_keys(holds), proposals)
    repos = groups.pop("discovery")
    config = args.state / CONFIG
    if config.exists():
        portfolio = json.loads(config.read_text())
        queues, _ = from_state(args.state, focus, ledger, hold_keys(holds), portfolio)
        eligible = [r["repository"] for r in queues["discovery"]]
        groups["recheck"].extend(r for r in repos if r not in eligible)
        repos = [r for r in eligible if r in repos]
        if "tier_sizes" in portfolio:
            monitored = {r["repository"] for r in queues["discovery"] if r["tier"] == 3}
            groups["monitor"] = [r for r in repos if r in monitored]
    activity = fetch(repos, ledger)
    if args.queue:
        from .campaign import owner_guard
        from .pace.flow import screen
        with owner_guard(args.state) as control:
            groups["screen"] = screen(args.state, control, activity)
    print(json.dumps(dict(**groups, activity=activity), indent=2))


if __name__ == "__main__":
    main()
