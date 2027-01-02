"""Find evidence-backed contacts for active PRs awaiting review or CI approval."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import re
from pathlib import Path, PurePosixPath
import time

from .contribution_policy import entry, restriction
from .github import PR_URL, gh_json, requested_reviewers
from .upstream_ci import REPO_AFFILIATION
from .upstream_next import read, write


def pages(endpoint):
    return [
        row
        for page in gh_json("api", "--paginate", "--slurp", endpoint)
        for row in page
    ]


def pr_discussion(repo, number):
    pull = f"repos/{repo}/pulls/{number}"
    return (pages(f"{pull}/reviews") + pages(f"{pull}/comments")
            + pages(f"repos/{repo}/issues/{number}/comments"))


def areas(files):
    return {str(PurePosixPath(row["filename"]).parent) for row in files}


GATES = {"await_maintainer_review", "await_approval"}


def gate(row):
    return (row.get("review") or {}).get("action") or row.get("ci_action")


def repository_history(repo):
    recent = gh_json("pr", "list", "-R", repo, "--state", "merged", "--limit", "15",
                     "--json", "number,url,mergedAt,mergedBy,author")

    def inspect(pr):
        endpoint = f"repos/{repo}/pulls/{pr['number']}"
        return pr, areas(pages(f"{endpoint}/files")), pages(f"{endpoint}/reviews")

    with ThreadPoolExecutor(max_workers=4) as workers:
        return list(workers.map(inspect, recent))


def review_requested(endpoint, pr):
    return bool(pr["requested_reviewers"] or pr["requested_teams"] or requested_reviewers(endpoint))


def discover(repo, number, head, history=None):
    endpoint = f"repos/{repo}/pulls/{number}"
    target = gh_json("api", endpoint)
    if target["state"] != "open" or target["draft"] or target["head"]["sha"] != head:
        raise ValueError("The PR changed. Refresh the queue first.")
    files = areas(pages(f"{endpoint}/files"))
    discussion = pr_discussion(repo, number)
    excluded = {target["user"]["login"].casefold()}
    excluded.update(user["login"].casefold() for user in target["requested_reviewers"])
    excluded.update(row["user"]["login"].casefold() for row in discussion if row.get("user"))
    for row in discussion:
        excluded.update(re.findall(r"(?<![\w@])@([a-z0-9-]+)", (row.get("body") or "").casefold()))
    evidence = defaultdict(list)
    if history is None:
        history = repository_history(repo)
    for pr, related_files, reviews in history:
        overlap = sorted(files & related_files)
        participants = defaultdict(set)
        for row in reviews:
            user = row.get("user")
            if (overlap and user and user["type"] == "User"
                    and row["author_association"] in REPO_AFFILIATION
                    and row["state"] in {"APPROVED", "CHANGES_REQUESTED", "COMMENTED"}):
                participants[user["login"]].add("review")
        merger = pr.get("mergedBy") or {}
        if merger.get("login") and merger["login"].casefold() != "github-actions" and not merger.get("is_bot"):
            participants[merger["login"]].add("merge")
        for login, roles in participants.items():
            if login.casefold() not in excluded and not login.endswith("[bot]"):
                evidence[login].append({"url": pr["url"], "merged_at": pr["mergedAt"],
                                        "areas": overlap, "roles": sorted(roles)})
    tagged = any("<!-- delivery-proof-review-request -->" in (row.get("body") or "")
                 for row in discussion)
    candidates = [
        {"login": login, "evidence": sorted(rows, key=lambda row: row["merged_at"], reverse=True)}
        for login, rows in evidence.items()
    ]
    candidates.sort(key=lambda row: row["login"].casefold())
    candidates.sort(key=lambda row: (
        sum(bool(pr["areas"]) and "review" in pr["roles"] for pr in row["evidence"]),
        sum(bool(pr["areas"]) for pr in row["evidence"]),
        len(row["evidence"]), row["evidence"][0]["merged_at"]), reverse=True)
    return {
        "already_tagged": tagged,
        "prior_mentions": sorted({login for row in discussion for login in
                                   re.findall(r"(?<![\w@])@([a-z0-9-]+)",
                                              (row.get("body") or "").casefold())}),
        "review_requested": review_requested(endpoint, target),
        "candidates": candidates,
    }


def contact_allowed(coverage, url, reason, login):
    """Apply recorded preferences to suggestions and recheck them before sending."""
    repo = PR_URL.fullmatch(url)[1].casefold()
    policy = entry(coverage, repo)
    if restriction(policy, "comments", "disclosure"):
        return False
    muted = {name.casefold() for name in policy.get("no_ping", [])}
    if "*" in muted or login.casefold() in muted:
        return False
    if reason == "await_approval":
        return (policy.get("ci_requests") == "welcome"
                and "https://" in policy.get("ci_guidance", ""))
    return True


def outreach_batches(results, coverage=None):
    batches = defaultdict(list)
    for url, result in results.items():
        if (result["already_tagged"] or result["review_requested"]
                or result["prior_mentions"] or not result["candidates"]):
            continue
        login = result["candidates"][0]["login"]
        if not contact_allowed(coverage or {}, url, result["gate"], login):
            continue
        repo, _ = PR_URL.fullmatch(url).groups()
        batches[repo, result["gate"], login].append(url)
    return [{"repository": repo, "gate": reason, "login": login, "pull_requests": urls}
            for (repo, reason, login), urls in batches.items()]


def reviewer_candidates(pending, cached, now):
    results, history = {}, {}
    for row in pending:
        url = row["url"]
        identity = {"head": row["head"], "gate": gate(row), "updated_at": row.get("updated_at"),
                    "checked_review_requests": True}
        prior = cached.get(url, {})
        observed = prior.get("observed_at", 0)
        if (type(observed) in (int, float) and 0 <= now - observed < 86400
                and all(prior.get(key) == value for key, value in identity.items())):
            results[url] = prior
            continue
        repo, number = PR_URL.fullmatch(url).groups()
        if repo not in history:
            history[repo] = repository_history(repo)
        results[url] = {**identity, "observed_at": now,
                        **discover(repo, number, row["head"], history[repo])}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--pr")
    parser.add_argument("--if-stale", action="store_true", help="Reuse a report for 24 hours on the same heads")
    parser.add_argument("--tag", metavar="LOGIN", help="Post one reviewer mention on --pr")
    args = parser.parse_args()
    if args.tag and not args.pr:
        parser.error("--tag requires --pr")
    board = read(args.state / "queue.json", {"pull_requests": []})
    holds = read(args.state / "engagement-holds.json", [])
    held = {value.casefold() for hold in holds if hold["state"] == "do_not_engage"
            for value in (hold.get("repository"), hold.get("organization")) if value}
    scope = {r["repository"].casefold() for r in board.get("focus", {}).get("repositories", [])}
    pending = [
        row for row in board["pull_requests"]
        if (row["tier"] == "active" or
            (not args.tag and row["tier"] == "tracked" and row["repository"].casefold() in scope))
        and gate(row) in GATES
        and not held.intersection({row["repository"].casefold(), row["repository"].split("/")[0].casefold()})
        and (args.pr is None or row["url"] == args.pr)
    ]
    if args.pr and not pending:
        parser.error("PR must be in the active queue and waiting for review or workflow approval")
    output = args.state / "reviewer-candidates.json"
    plan = args.state / "reviewer-outreach.json"
    receipts_path = args.state / "outreach-receipts.json"
    cached = read(output, {}) if args.if_stale and not args.pr else {}
    results = {} if args.tag else reviewer_candidates(pending, cached, time.time())
    if args.tag:
        repo, number = PR_URL.fullmatch(args.pr).groups()
        from .upstream_outreach import send
        head = pending[0]["head"]
        result = discover(repo, number, head)
        login = next((candidate["login"] for candidate in result["candidates"]
                      if candidate["login"].casefold() == args.tag.casefold()), None)
        if login is None:
            parser.error("Login lacks matching review evidence")
        results[args.pr] = {"head": head, **result}
        reason = gate(pending[0])
        request = ("Would you be able to approve the held GitHub Actions runs?"
                   if reason == "await_approval"
                   else "Would you be able to review this when you have time?")
        try:
            send(args.state, {"login": login, "gate": reason, "pull_requests": [args.pr],
                              "heads": {args.pr: head}, "body": f"@{login} {request}"})
        except ValueError as exc:
            parser.error(str(exc))
    if args.pr is None:
        from datetime import datetime, timezone
        from .upstream_outreach import COOLDOWN
        with (args.state / ".reviewer-tag.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            receipts = read(receipts_path, [])
            attempted = {url for receipt in receipts for url in receipt["batch"]["pull_requests"]}
            now = datetime.now(timezone.utc)
            cooling = {receipt["batch"]["login"].casefold() for receipt in receipts
                       if now - datetime.fromisoformat(receipt["at"]) < COOLDOWN}
            batches = outreach_batches(
                {url: result for url, result in results.items() if url not in attempted},
                read(args.state / "coverage.json", {}),
            )
            write(plan, [batch for batch in batches if batch["login"].casefold() not in cooling])
            write(output, results)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
