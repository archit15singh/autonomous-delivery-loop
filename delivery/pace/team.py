"""Read-only suggestions for the owner's native agents. No leases or publication."""
import json

from delivery.intake_activity import partition
from delivery.portfolio import intake
from delivery.upstream_brief import version


def plan(data, brief, jobs, candidates, slots, busy):
    if slots < 1:
        raise ValueError("Provide the number of free agent slots")
    if brief["warnings"] or brief["unfinished"] or not data.get("portfolio"):
        return []
    used = {repo.casefold() for repo in busy}
    repos = {p["url"]: p["repository"] for p in data["queue"]["pull_requests"]}
    repos.update({key: p["repository"] for key, p in data["proposals"].items()})
    last = brief["last"]
    if last and not last.get("result") and last["choice"] != "intake":
        if last["choice"] not in repos:
            return []
        used.add(repos[last["choice"]].casefold())
    screened = set()
    for path in jobs.iterdir():
        if path.name.startswith("screen-") and path.suffix == ".done":
            screened.update(path.stem.split("-")[1:])
        if path.suffix == ".failed":
            return []
        if path.suffix not in {".ready", ".running", ".reserve"}:
            continue
        job = json.loads(path.read_text())
        args = job["args"]
        if "--item" in args:
            item = args[args.index("--item") + 1]
            if item not in repos:
                return []
            used.add(repos[item].casefold())
        elif path.name.startswith("screen-"):
            for row in json.loads(job["packet"].split("\n", 1)[1]):
                used.add(row["repo"].casefold())

    assignments = []
    for row in candidates:
        repo = row["repo"].casefold()
        if repo in used or row["item"] not in brief["options"]:
            continue
        if row["state"] == "refresh" and version([row["item"], row["evidence"]]) in screened:
            continue
        role = "implementation" if row["state"] in {"qualified", "implementation"} else "follow-up"
        assignments.append(dict(role=role, **row))
        used.add(repo)
        if len(assignments) == slots:
            return assignments

    holds = set(brief["holds"])
    focus, ledger = data["focus"], data["coverage"]
    eligible = set(partition(focus, ledger, holds, data["proposals"])["discovery"])
    queues, _ = intake(focus, ledger, holds, data["portfolio"], data["queue"],
                       data["merge-paths"], data["learning"], data["pass"])
    # Preserve portfolio ordering among peers. Prefer qualified leads and active reviewers.
    leads = {}
    for lead in queues["autonomous"]:
        if lead["issue"].casefold() not in holds:
            leads.setdefault(lead["repository"], lead)

    def priority(row):
        return (row["repository"] not in leads, row.get("history", {}).get("reviewed_merges", 0) < 2)

    for row in sorted(queues["discovery"], key=priority):
        repo = row["repository"]
        if repo not in eligible or repo.casefold() in used:
            continue
        history = row.get("history", {})
        assignments.append(dict(role="discovery", repo=repo, cursor=ledger[repo]["cursor"],
                                issue=leads.get(repo, {}).get("issue"),
                                reviewed_merges=history.get("reviewed_merges", 0),
                                response_percent=history.get("response_percent")))
        used.add(repo.casefold())
        if len(assignments) == slots:
            break
    return assignments
