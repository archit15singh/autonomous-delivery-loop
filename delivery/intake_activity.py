"""Activity hints for repeat intake with optional claim-bound local screening."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess

from .contribution_policy import SUBMISSION, restriction
from .portfolio import CONFIG, cursor, from_state
from .run_state import record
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
        elif any(
            entry.get("repository") != repo
            or entry.get("state") not in {"candidate", "dropped", "published", "closed", "merged"}
            for entry in records
        ):
            group = "represented"
        elif restriction(row, *SUBMISSION) or row.get("next_owner") != "ADL":
            group = "recheck"
        else:
            group = "discovery"
        groups[group].append(repo)
    return groups


def query(repos, shared=False, pages=None):
    extra = "bodyText authorAssociation comments(last:3){nodes{authorAssociation bodyText url}}" if shared else ""
    if shared:
        extra += """
          timelineItems(last:5,itemTypes:[CROSS_REFERENCED_EVENT]){
            nodes{... on CrossReferencedEvent{source{... on PullRequest{state repository{nameWithOwner}}}}}
          }"""
    fields = []
    for index, repo in enumerate(repos):
        org, name = map(json.dumps, repo.split("/"))
        after = (pages or {}).get(repo)
        page = ",after:" + json.dumps(after) if after else ""
        fields.append(f'r{index}:repository(owner:{org},name:{name})' + """{
          nameWithOwner
          issues(first:1,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{updatedAt url title state assignees(first:1){totalCount}}}
          recent:issues(first:10""" + page + """,states:[OPEN],orderBy:{field:UPDATED_AT,direction:DESC}){
            pageInfo{hasNextPage endCursor}
            nodes{updatedAt url title state """ + extra + """
                  assignees(first:1){totalCount}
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


def covered(issue, coverage, proposals):
    if any(p.get("state") not in {"candidate", "dropped"} and
           (p.get("issue") or "").casefold() == issue.casefold() for p in proposals.values()):
        return True
    number = issue.rsplit("/", 1)[-1]
    return bool(re.search(rf"#{number}\b", coverage.get("next_action", "")))


def out_of_scope(title, body):
    return bool(re.search(r"(?i)\b(cuda|gpus?|ptx|nccl|rocm|device-side|simt|tensor cores?)\b", title + " " + body)
                or re.search(r"(?i)\b(license|licensing)\b", title))


def lead(repo, issue):
    """Only dispatch concrete, apparently unclaimed reports. Owner verifies live."""
    url = issue.get("url", "")
    if (issue.get("state") != "OPEN" or not re.fullmatch(re.escape(f"https://github.com/{repo}/issues/") + r"[1-9]\d*", url)
            or issue.get("assignees", {}).get("totalCount") != 0
            or issue.get("closedByPullRequestsReferences", {}).get("totalCount") != 0):
        return None
    if "comments" not in issue or out_of_scope(issue["title"], issue.get("bodyText", "")[:900]):
        return None
    # A cross-reference need not use closing keywords. Full pagination stays in check-issue.
    for event in issue.get("timelineItems", {}).get("nodes", []):
        source = (event or {}).get("source") or {}
        if (source.get("state") == "OPEN"
                and (source.get("repository") or {}).get("nameWithOwner", "").casefold() == repo.casefold()):
            return None
    labels = [item["name"].casefold() for item in issue["labels"]["nodes"]]
    comments = issue["comments"]["nodes"]
    title = issue["title"]
    if {"duplicate", "wontfix", "invalid", "question", "support"} & set(labels):
        return None
    if re.search(r"(?i)\b(cuda|ptx|gpus?|rocm|nccl)\b|^how (to|should|can|do)",
                 " ".join([title, *labels])):
        return None
    claim = (r"(?i)\b(?:i(?:'|’)?m working on|i am working on|started working on|"
             r"i(?:'|’)?ll (?:take|work on)|assign (?:it |this )?to me|already fixed|"
             r"fixed (?:in|by) #|#?\d+ already does|opened (?:a |the )?pr)")
    if any(re.search(claim, c["bodyText"]) for c in comments):
        return None
    demand = any(c["authorAssociation"] in {"OWNER", "MEMBER", "COLLABORATOR"} for c in [issue, *comments])
    return dict(issue=url, title=title[:180], updated=issue["updatedAt"], labels=labels,
                invited=bool({"help wanted", "contributions welcome", "contributions-welcome"} & set(labels)),
                maintainer=demand, body=issue["bodyText"][:900],
                comments=[dict(url=c["url"], text=c["bodyText"][:350]) for c in comments])


def fresh_sample(snapshot, claim, now):
    return (snapshot.get("claim") == claim and
            0 <= (now - datetime.fromisoformat(snapshot["at"])).total_seconds() < 3600)


def fetch(repos, ledger, backlog=None, *, pages=None, failed=None):
    activity = {}
    shared = backlog is not None
    size = 5 if shared else 20

    def read_batch(batch):
        try:
            raw = subprocess.check_output(["gh", "api", "graphql", "-f", "query=" + query(batch, shared, pages)])
            response = json.loads(raw)
            return batch, changes(batch, ledger, response), response["data"]
        except (subprocess.CalledProcessError, ValueError):
            if failed is None:
                raise
            return batch, None, None

    batches = [repos[i:i + size] for i in range(0, len(repos), size)]
    with ThreadPoolExecutor(max_workers=3 if shared else 1) as pool:
        for batch, delta, data in pool.map(read_batch, batches):
            if delta is None:
                failed.extend(batch)
                continue
            activity.update(delta)
            if shared:
                for i, repo in enumerate(batch):
                    recent = data[f"r{i}"]["recent"]
                    if pages is not None:
                        info = recent["pageInfo"]
                        if info["hasNextPage"]:
                            end = info["endCursor"]
                            if not end or end == pages.get(repo):
                                if failed is None:
                                    raise ValueError(f"Non-advancing issue cursor for {repo}")
                                failed.append(repo)
                                del activity[repo]
                                continue
                            pages[repo] = end
                        else:
                            pages.pop(repo, None)
                    rows = {r["issue"]: r for r in backlog.get(repo, [])}
                    for issue in recent["nodes"]:
                        rows.pop(issue["url"], None)
                        if row := lead(repo, issue):
                            rows[row["issue"]] = row
                    backlog[repo] = list(rows.values())
    return activity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--queue", action="store_true", help="Queue fresh read-only issue screening under the active claim")
    parser.add_argument("--older", nargs="+", metavar="OWNER/REPO", help="Continue the saved issue sample")
    args = parser.parse_args()
    if args.older and not args.queue:
        parser.error("--older requires --queue")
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
    if not args.queue:
        activity = fetch(repos, ledger)
    else:
        from .campaign import owner_guard
        from .pace.flow import screen
        path = args.state / "pace" / "leads.json"
        with owner_guard(args.state) as control:
            claim = control["claimed_at"]
            start = datetime.now(timezone.utc)
            original = path.read_bytes() if path.exists() else None
            sample = dict(claim=claim, at=start.isoformat(), repos={}, pages={})
            if args.older:
                sample = json.loads(original or b"{}")
                if not fresh_sample(sample, claim, start):
                    raise ValueError("Refresh intake before continuing this sample")
                allowed = set(sample.get("pages", {})) | set(sample.get("failed", []))
                if not set(args.older) <= allowed.intersection(repos):
                    raise ValueError("No eligible continuation for requested repositories")
                repos = [repo for repo in repos if repo in args.older]
        failed = sorted(set(sample.get("failed", [])) - set(repos))
        activity = fetch(repos, ledger, sample["repos"], pages=sample["pages"], failed=failed)
        groups["failed"] = sample["failed"] = failed
        with owner_guard(args.state) as control:
            if control["claimed_at"] != claim:
                raise ValueError("Claim changed during intake")
            if (path.read_bytes() if path.exists() else None) != original:
                raise ValueError("Issue sample changed during intake")
            record(path, sample)
            groups["screen"] = screen(args.state, control, activity)
        # Keep comment bodies out of CLI output after both lanes have screened them.
        for delta in activity.values():
            for issue in delta.get("recent", []):
                for key in ("bodyText", "authorAssociation", "comments"):
                    issue.pop(key, None)
    print(json.dumps(dict(**groups, activity=activity), indent=2))


if __name__ == "__main__":
    main()
