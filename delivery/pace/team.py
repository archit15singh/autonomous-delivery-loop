"""Read-only suggestions for the owner's native agents. No leases or publication."""
from collections import Counter
import json
import re

from delivery.contribution_policy import entry, restriction
from delivery.intake_activity import covered, out_of_scope, partition
from delivery.portfolio import intake
from delivery.upstream_brief import version


def job_state(data, brief, jobs, busy, skipped):
    used = {repo.casefold() for repo in busy}
    repos = {p["url"]: p["repository"] for p in data["queue"]["pull_requests"]}
    repos.update({key: p["repository"] for key, p in data["proposals"].items()})
    last = brief["last"]
    if last and not last.get("result") and last["choice"] != "intake":
        if last["choice"] not in repos:
            return None
        used.add(repos[last["choice"]].casefold())
    screened = set()
    for path in jobs.iterdir():
        if path.name.startswith("screen-") and path.suffix == ".done":
            screened.update(path.stem.split("-")[1:])
        if path.suffix == ".failed":
            skipped["failed_job"] += 1
            return None
        if path.suffix not in {".ready", ".running", ".reserve"}:
            continue
        job = json.loads(path.read_text())
        args = job["args"]
        if "--item" in args:
            item = args[args.index("--item") + 1]
            if item not in repos:
                return None
            used.add(repos[item].casefold())
        elif path.name.startswith("screen-"):
            for row in json.loads(job["packet"].split("\n", 1)[1]):
                used.add(row["repo"].casefold())
    return used, screened


def plan(data, brief, jobs, candidates, slots, busy, backlog=None, done=(), *, skipped=None, available=None):
    if skipped is None:
        skipped = Counter()
    if slots < 1:
        raise ValueError("Provide the number of free agent slots")
    if brief["warnings"] or brief["unfinished"] or not data.get("portfolio"):
        return []
    state = job_state(data, brief, jobs, busy, skipped)
    if state is None:
        return []
    used, screened = state

    assignments = []
    for row in candidates:
        repo = row["repo"].casefold()
        if repo in used or row["item"] not in brief["options"]:
            skipped["busy_or_unavailable"] += 1
            continue
        if row["state"] == "refresh" and version([row["item"], row["evidence"]]) in screened:
            skipped["already_screened"] += 1
            continue
        role = "implementation" if row["state"] in {"qualified", "implementation"} else "follow-up"
        if role == "implementation" and restriction(entry(data["coverage"], row["repo"]), "code"):
            skipped["publication_gate"] += 1
            continue
        assignments.append(dict(role=role, **row))
        used.add(repo)
        if len(assignments) == slots:
            return assignments

    holds = set(brief["holds"])
    focus, ledger = data["focus"], data["coverage"]
    eligible = set(partition(focus, ledger, holds, data["proposals"])["discovery"])
    queues, _ = intake(focus, ledger, holds, data["portfolio"], data["queue"],
                       data["merge-paths"], data["learning"], data["pass"])
    # Keep portfolio order for ties. An empty snapshot never launches blind searches.
    qualified = {row["issue"]: -i for i, row in enumerate(queues["autonomous"])}
    pool = []
    for row in queues["discovery"]:
        repo = row["repository"]
        if repo not in eligible or repo.casefold() in used:
            continue
        if available is not None:
            available.append(repo)
        history = row.get("history", {})
        for lead in (backlog or {}).get(repo, []):
            url = lead["issue"]
            key = version([url, lead["updated"]])
            if key in done:
                skipped["reviewed_lead"] += 1
                continue
            if url.casefold() in holds or covered(url, ledger[repo], data["proposals"]):
                skipped["held_or_covered"] += 1
                continue
            body = lead.get("body", "")
            if out_of_scope(lead.get("title", ""), body):
                skipped["out_of_scope"] += 1
                continue
            repro = bool(re.search(r"(?i)reproduc|expected behavior|code sample|```", body))
            priority = (url in qualified, qualified.get(url, 0), lead["invited"], lead["maintainer"], repro,
                        "bug" in lead["labels"], history.get("reviewed_merges", 0) >= 2,
                        lead["updated"])
            role = "reproduction" if repro else "discovery"
            pool.append((priority, dict(role=role, repo=repo, cursor=ledger[repo]["cursor"],
                                        evidence=key, **lead)))
    for _, task in sorted(pool, key=lambda pair: pair[0], reverse=True):
        repo = task["repo"].casefold()
        if repo in used:
            skipped["busy"] += 1
            continue
        assignments.append(task)
        used.add(repo)
        if len(assignments) == slots:
            break
    return assignments
