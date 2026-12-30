"""Verify the public handoff from an issue-backed proposal to its pull request."""

import re

from .github import LOOKUP_ERRORS, PR_URL, gh_json, requested_reviewers
from .work_intake import ISSUE_URL, issue_coverage


def _github_reference(url, repository, number):
    qualified = re.escape(repository)
    return (
        re.escape(url) + r"(?=$|[\s).,;:#>\]])"
        + rf"|(?<![\w./-])(?:{qualified})?\#{number}\b"
    )


def inspect(proposal, *, author=None):
    issue = proposal.get("issue", "")
    match = ISSUE_URL.fullmatch(issue)
    if not match or match[1].casefold() != proposal["repository"].casefold():
        raise ValueError("Handoff requires a same-repository issue")
    repository, number = match.groups()
    result = {"issue": issue, "proposal": proposal["id"], "state": proposal["state"]}
    if proposal["state"] == "ready":
        coverage = issue_coverage(issue, reviewed_non_fixes=proposal.get("reviewed_non_fixes", []))
        result["coverage"] = coverage
        result["next"] = (
            "Recheck assignments, overlap and current base before opening the verified PR under supervision."
            if coverage["route"] == "eligible" else "Resolve live issue coverage before publishing."
        )
        return result
    if proposal["state"] != "published":
        return {**result, "next": "Complete verification and record a ready proposal."}

    pr_url = proposal.get("pr", "")
    pr_match = PR_URL.fullmatch(pr_url)
    if not pr_match or pr_match[1].casefold() != repository.casefold():
        raise ValueError("Handoff requires a same-repository pull request")
    if author is None:
        author = gh_json("api", "user")["login"]
    pr = gh_json("pr", "view", pr_url, "--json",
                 "author,body,closingIssuesReferences,headRefOid,isDraft,reviewDecision,reviewRequests,state,url")
    if pr["url"].casefold() != pr_url.casefold() or pr["author"]["login"].casefold() != author.casefold():
        raise ValueError("The linked pull request is not owned by the authenticated contributor")
    if pr["state"] == "OPEN" and not pr["reviewRequests"]:
        pr["reviewRequests"] = requested_reviewers(f"repos/{repository}/pulls/{pr_match[2]}")
    closing_references = {row["url"].casefold() for row in pr["closingIssuesReferences"]}
    pages = gh_json("api", "--paginate", "--slurp", f"repos/{repository}/issues/{number}/comments")
    pr_link = re.compile(_github_reference(pr_url, repository, pr_match[2]), re.IGNORECASE)
    issue_notes = [
        row["html_url"] for page in pages for row in page
        if (row.get("user") or {}).get("login", "").casefold() == author.casefold()
        and pr_link.search(row.get("body") or "")
    ]
    reference = rf"(?:{_github_reference(issue, repository, number)})"
    body = pr["body"] or ""
    body_link = re.search(
        rf"(?im)^\s*(?:[-*]\s+)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+{reference}", body,
    )
    related = re.search(rf"(?im)^\s*(?:[-*]\s+)?(?:refs?|related to|part of|for)\s+{reference}", body)
    linked = issue.casefold() in closing_references
    if pr["state"] != "OPEN":
        next_step = "Record the terminal result and reconcile the issue."
    elif pr["reviewDecision"] == "CHANGES_REQUESTED":
        next_step = "Read the requested changes and verify the next revision."
    elif not (linked or body_link or related):
        next_step = "Add an issue reference to the PR under supervision, using closing language if it resolves the issue."
    elif not issue_notes:
        next_step = "Check repository norms and post one issue update under supervision when useful."
    elif pr["isDraft"]:
        next_step = "Finish draft requirements before asking for review."
    elif pr["reviewDecision"] == "APPROVED":
        next_step = "Monitor the approved PR for remaining checks and maintainer action."
    elif pr["reviewRequests"]:
        next_step = "Monitor the existing review request."
    else:
        next_step = "Check live gates and reviewer eligibility before any supervised review request."
    return {**result, "pr": pr_url, "pr_state": pr["state"], "head": pr["headRefOid"],
            "draft": pr["isDraft"], "closing_link": linked, "closing_reference_in_body": bool(body_link),
            "related_reference_in_body": bool(related),
            "issue_notes": issue_notes, "review_decision": pr["reviewDecision"],
            "review_requests": pr["reviewRequests"], "next": next_step}


def inspect_published(proposals):
    """Audit issue-backed publications while retaining successful reads on partial failure."""
    selected = [p for p in proposals if p["state"] == "published" and p.get("issue")]
    items, errors = [], []
    if selected:
        author = gh_json("api", "user")["login"]
        for proposal in selected:
            try:
                items.append(inspect(proposal, author=author))
            except LOOKUP_ERRORS as exc:
                errors.append({"proposal": proposal["id"], "issue": proposal["issue"],
                               "pr": proposal.get("pr"), "error": str(exc)})
    return {"items": items, "errors": errors}
