"""Route candidate issues and prepare review findings for the next worker."""
import json
from pathlib import Path
import re
import subprocess

from .github import LOOKUP_ERRORS, PR_URL, gh_json


ISSUE_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([1-9][0-9]*)", re.ASCII)

ISSUE_COVERAGE_QUERY = """
query($owner:String!, $repo:String!, $number:Int!, $after:String) {
  repository(owner:$owner, name:$repo) {
    issue(number:$number) {
      state stateReason
      closedByPullRequestsReferences(first:100, includeClosedPrs:true) {
        nodes { state url }
        pageInfo { hasNextPage }
      }
      timelineItems(first:100, after:$after, itemTypes:[CROSS_REFERENCED_EVENT]) {
        nodes {
          ... on CrossReferencedEvent {
            source {
              ... on PullRequest { state url repository { nameWithOwner } }
            }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""


def issue_coverage(url, *, reviewed_non_fixes=()):
    """Read an issue's current state and recorded fix or overlap evidence."""
    match = ISSUE_URL.fullmatch(url)
    if not match:
        raise ValueError("expected an exact GitHub issue URL")
    repository, number = match.groups()
    owner, repo = repository.split("/")
    args = ("api", "graphql", "-f", f"query={ISSUE_COVERAGE_QUERY}",
            "-f", f"owner={owner}", "-f", f"repo={repo}", "-F", f"number={number}")
    refs = {}
    linked = {}
    cursors = set()
    cursor = ()
    complete = False
    try:
        while True:
            issue = gh_json(*args, *cursor)["data"]["repository"]["issue"]
            if issue["state"] != "OPEN":
                reason = {"COMPLETED": "already_solved", "DUPLICATE": "duplicate_issue"}
                return {"route": "skip", "reason": reason.get(issue["stateReason"], "issue_not_open")}
            closers = issue["closedByPullRequestsReferences"]
            linked.update((pr["url"], pr["state"]) for pr in closers["nodes"])
            timeline = issue["timelineItems"]
            for event in timeline["nodes"]:
                pr = (event or {}).get("source") or {}
                if pr.get("repository", {}).get("nameWithOwner", "").casefold() == repository.casefold():
                    refs[pr["url"]] = pr["state"]
            page = timeline["pageInfo"]
            if not page["hasNextPage"]:
                complete = not closers["pageInfo"]["hasNextPage"]
                break
            after = page["endCursor"]
            if not after or after in cursors:
                break
            cursors.add(after)
            cursor = ("-f", f"after={after}")
    except LOOKUP_ERRORS:
        pass

    for route, reason, prs in (
        ("skip", "existing_open_pr", [pr for pr, state in (refs | linked).items() if state == "OPEN"]),
        ("skip", "already_solved", [pr for pr, state in linked.items() if state == "MERGED"]),
    ):
        if prs:
            return {"route": route, "reason": reason, "related_prs": sorted(prs)}
    if not complete:
        return {"route": "wait", "reason": "issue_coverage_incomplete"}
    merged_refs = {pr for pr, state in refs.items() if state == "MERGED" and pr not in linked}
    reviewed = set(reviewed_non_fixes)
    if reviewed - merged_refs:
        return {"route": "wait", "reason": "reviewed_reference_not_found",
                "related_prs": sorted(reviewed - merged_refs)}
    if merged_refs - reviewed:
        return {"route": "wait", "reason": "merged_reference_needs_review",
                "related_prs": sorted(merged_refs - reviewed)}
    result = {"route": "eligible", "reason": "no_recorded_fix"}
    closed = sorted(pr for pr, state in (refs | linked).items() if state == "CLOSED")
    if closed:
        result["closed_unmerged_prs"] = closed
    return result


def load_engagement_holds():
    """Share the operator's private policy across linked Git worktrees."""
    try:
        listing = subprocess.run(["git", "worktree", "list", "--porcelain", "-z"],
                                 text=True, capture_output=True, check=False)
    except FileNotFoundError:
        listing = None
    roots = [Path.cwd()]
    if listing and listing.returncode == 0:
        roots = [Path(field.removeprefix("worktree ")) for field in listing.stdout.split("\0")
                 if field.startswith("worktree ")]
    paths = {roots[0] / ".adl" / "upstream-ci", Path.cwd() / ".adl" / "upstream-ci"}
    for root in roots:
        pointer = root / ".adl" / "active-campaign"
        if pointer.is_file():
            state = Path(json.loads(pointer.read_text()))
            if not state.is_absolute() or not state.is_dir():
                raise ValueError("invalid campaign path for engagement holds")
            paths.update((root / ".adl" / "upstream-ci", state))
    holds = {}
    for folder in sorted(paths):
        holds.update(read_holds(folder / "engagement-holds.json"))
    return holds


def read_holds(path):
    try:
        records = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(records, list):
        raise ValueError("engagement holds must be a list")
    holds = {}
    for record in records:
        if not isinstance(record, dict) or record.get("state") != "do_not_engage":
            raise ValueError("expected a reviewed engagement hold")
        scope = record.get("scope")
        key = record.get(scope) if scope in ("organization", "repository") else None
        source = record.get("source")
        if not isinstance(key, str) or not key or not isinstance(source, str):
            raise ValueError("engagement hold requires a target and evidence")
        key = key.casefold()
        pr = PR_URL.fullmatch(source)
        target = pr[1] if pr else source.removeprefix("https://github.com/")
        expected = target.split("/", 1)[0] if scope == "organization" else target
        if (not re.fullmatch(r"[\w.-]+/[\w.-]+", target, re.ASCII)
                or not source.startswith("https://github.com/") or expected.casefold() != key or key in holds):
            raise ValueError("engagement hold needs distinct evidence for the blocked target")
        holds[key] = source
    return holds


def engagement_hold(url, holds):
    issue = ISSUE_URL.fullmatch(url) if isinstance(url, str) else None
    if not issue:
        return None
    repo = issue[1].casefold()
    source = holds.get(repo) or holds.get(repo.split("/", 1)[0])
    if source:
        return {"route": "skip", "reason": "upstream_engagement_blocked", "evidence": source}


def intake(issue, *, holds=None):
    """Route repository facts supplied by an authenticated intake or the operator."""
    blocked = engagement_hold(issue.get("issue"), holds or {})
    if blocked:
        return blocked
    for key, reason in (("engagement_blocked", "upstream_engagement_blocked"),
                        ("solved", "already_solved"), ("duplicate", "existing_fix"), ("assigned", "existing_claim"),
                        ("maintainer_only", "maintainer_owned"), ("locked", "locked")):
        if issue.get(key) is True:
            return {"route": "skip", "reason": reason}
    if issue.get("state") != "OPEN":
        return {"route": "skip", "reason": "issue_not_open"}
    if issue.get("policy_checked") is not True:
        return {"route": "wait", "reason": "contribution_policy_unchecked"}
    if issue.get("human_alignment_required") is True:
        url = issue.get("issue", "")
        evidence = issue.get("human_alignment_evidence")
        if (not isinstance(evidence, str) or not url
                or not re.fullmatch(re.escape(url) + r"#issuecomment-[1-9][0-9]*", evidence)):
            return {"route": "wait", "reason": "human_alignment_required"}
    if issue.get("scope_agreed") is not True:
        return {"route": "plan", "reason": "scope_unconfirmed"}
    if not issue.get("reproduction"):
        return {"route": "investigate", "reason": "reproduction_missing"}
    cases = issue.get("acceptance", {})
    if not all(cases.get(kind) for kind in ("expected", "control", "boundary")):
        return {"route": "plan", "reason": "acceptance_examples_missing"}
    return {"route": "implement", "reason": "scoped_reproducible_issue", "acceptance": cases}


def rank_issues(candidates, *, holds=None):
    """Order eligible issues using reviewed facts; keep skipped issues visible."""
    if not isinstance(candidates, list):
        raise ValueError("expected a list of issue facts")
    rows = []
    seen = set()
    for item in candidates:
        url = item.get("issue", "") if isinstance(item, dict) else ""
        if not isinstance(url, str) or not ISSUE_URL.fullmatch(url):
            raise ValueError("each item requires an exact GitHub issue URL")
        if url.lower() in seen:
            raise ValueError("each issue must appear once")
        seen.add(url.lower())
        requested = item.get("maintainer_requested", False)
        impact, fit = item.get("impact"), item.get("repository_fit")
        effort = item.get("effort")
        if (type(requested) is not bool or type(impact) is not int or not 1 <= impact <= 5
                or type(fit) is not int or not 0 <= fit <= 100
                or type(effort) is not int or not 1 <= effort <= 5):
            raise ValueError("rank using impact 1–5, repository fit 0–100, and effort 1–5")
        row = {"issue": url, **intake(item, holds=holds), "maintainer_requested": requested,
               "impact": impact, "repository_fit": fit, "effort": effort}
        rows.append(row)
    eligible = sorted((row for row in rows if row["route"] == "implement"),
                      key=lambda row: (-row["maintainer_requested"], -row["impact"],
                                       -row["repository_fit"], row["effort"], row["issue"]))
    return {"next_issue": eligible[0]["issue"] if eligible else None, "eligible": eligible,
            "waiting_or_skipped": [row for row in rows if row["route"] != "implement"]}

def review_handoff(record, findings):
    actionable = []
    for finding in findings:
        if finding["head"] != record["head"]:
            continue
        if finding["disposition"] not in {"confirmed", "resolved", "maintainer_decision", "unverified"}:
            raise ValueError("invalid review disposition")
        if finding["disposition"] == "confirmed" and not finding.get("reproduction"):
            raise ValueError("confirmed feedback needs a reproduction")
        actionable.append(finding)
    return {"pr": record["url"], "head": record["head"], "base": record["base"],
            "findings": actionable, "ci": record["action"],
            "review": record.get("review", {}).get("action")}


def check_issue(url, facts, *, holds=None):
    """Refresh GitHub state, claim and linked fixes immediately before dispatch."""
    match = ISSUE_URL.fullmatch(url)
    if not match:
        raise ValueError("expected an exact GitHub issue URL")
    blocked = engagement_hold(url, holds or {})
    if blocked:
        return {**blocked, "issue": url}
    repository, number = match.groups()
    owner, repo = repository.split("/")
    query = """
    query($owner:String!, $repo:String!, $number:Int!) {
      repository(owner:$owner, name:$repo) {
        issue(number:$number) {
          state locked updatedAt assignees(first:1) { totalCount }
          closedByPullRequestsReferences(first:30, includeClosedPrs:true) {
            nodes { state }
            pageInfo { hasNextPage }
          }
        }
      }
    }
    """
    response = gh_json("api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}",
                       "-f", f"repo={repo}", "-F", f"number={number}")
    issue = response["data"]["repository"]["issue"]
    linked = issue["closedByPullRequestsReferences"]
    if linked["pageInfo"]["hasNextPage"]:
        return {"route": "wait", "reason": "linked_fixes_incomplete"}
    if facts.get("updated_at") and facts["updated_at"] != issue["updatedAt"]:
        return {"route": "wait", "reason": "issue_changed_since_intake"}
    return {**intake({**facts, "issue": url, "state": issue["state"], "locked": issue["locked"],
                      "assigned": issue["assignees"]["totalCount"] > 0,
                      "duplicate": facts.get("duplicate") is True or
                      any(pr["state"] in {"OPEN", "MERGED"} for pr in linked["nodes"])}),
            "issue": url, "updated_at": issue["updatedAt"]}
