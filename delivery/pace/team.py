"""Read-only suggestions for the owner's native agents. No leases or publication."""
import json
import re

from delivery.intake_activity import partition
from delivery.portfolio import intake
from delivery.upstream_brief import version


def plan(data, brief, jobs, candidates, slots, busy, backlog=None, done=()):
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
    # Keep portfolio order for ties. An empty snapshot never launches blind searches.
    qualified = {row["issue"] for row in queues["autonomous"]}
    pool = []
    for row in queues["discovery"]:
        repo = row["repository"]
        if repo not in eligible or repo.casefold() in used:
            continue
        history = row.get("history", {})
        for lead in (backlog or {}).get(repo, []):
            url = lead["issue"]
            key = version([url, lead["updated"]])
            number = url.rsplit("/", 1)[-1]
            if (key in done or url.casefold() in holds
                    or re.search(rf"#{number}\b", ledger[repo].get("next_action", ""))):
                # Existing coverage has an explicit wake condition. Check it separately.
                continue
            body = lead.get("body", "")
            if re.search(r"(?i)\b(cuda|gpus?|ptx|nccl|rocm|device-side|simt|tensor cores?)\b", lead.get("title", "") + " " + body):
                continue
            if re.search(r"(?i)\b(license|licensing)\b", lead.get("title", "")):
                continue
            repro = bool(re.search(r"(?i)reproduc|expected behavior|code sample|```", body))
            priority = (url in qualified, repro, lead["invited"], lead["maintainer"],
                        "bug" in lead["labels"], history.get("reviewed_merges", 0) >= 2,
                        lead["updated"])
            role = "reproduction" if repro else "discovery"
            pool.append((priority, dict(role=role, repo=repo, cursor=ledger[repo]["cursor"],
                                        evidence=key, **lead)))
    for _, task in sorted(pool, key=lambda pair: pair[0], reverse=True):
        repo = task["repo"].casefold()
        if repo in used:
            continue
        assignments.append(task)
        used.add(repo)
        if len(assignments) == slots:
            break
    return assignments
