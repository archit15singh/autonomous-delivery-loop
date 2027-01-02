"""Project the tracked PR and proposal lifecycles into one next-step queue."""

import argparse
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import re

from .github import PR_URL
from .run_state import record as write
from .upstream_holds import hold_keys
from .upstream_receipts import RECEIPT_FILE, published_urls
from .work_intake import ISSUE_URL, issue_coverage

PROPOSAL = {
    "candidate": "Identify a concrete issue and verify the need, contribution policy, and overlapping work.",
    "qualified": "Confirm scope and prepare a minimal change.",
    "implementation": "Implement the change and run focused tests.",
    "verification": "Record passing tests and prepare the proposed PR.",
    "ready": "Check publishing authorization and open the PR when authorized.",
}
TRANSITIONS = {
    "candidate": {"qualified", "dropped"},
    "qualified": {"candidate", "implementation", "dropped"},
    "implementation": {"qualified", "verification", "dropped"},
    "verification": {"implementation", "ready", "dropped"},
    "ready": {"verification", "published", "dropped"},
}
PR_ACTIONS = {
    "check_branch_update": ("refresh", "contributor", "Verify and test a refresh against the current base."),
    "resolve_conflicts": ("refresh", "contributor", "Resolve conflicts and test against the current base."),
    "inspect_review_feedback": ("changes_requested", "contributor", "Read feedback and address the actionable findings."),
    "investigate_failure": ("ci_failed", "contributor", "Investigate the failing check on the current head."),
    "complete_draft_requirements": ("draft", "contributor", "Verify the remaining draft requirements."),
    "await_approval": ("workflow_approval", "maintainer", "Wait for maintainer workflow approval."),
    "await_author_signoff": ("author_signoff", "user",
                             "Read the DCO check and wait for the commit author to resolve the sign-off."),
    "await_maintainer_review": ("review_pending", "maintainer", "Monitor for maintainer review."),
    "await_maintainer_merge": ("merge_pending", "maintainer", "Monitor for the maintainer merge decision."),
    "wait_for_ci": ("ci_pending", "github", "Monitor checks for the current head."),
}


def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def pr_signal(row):
    return row.get("review", {}).get("action") or row.get("ci_action")


def pr_evidence(row):
    review = row.get("review", {})
    evidence = {
        "reviews": sorted(map(lambda item: json.dumps(item, sort_keys=True), review.get("reviews", []))),
        "threads": sorted(map(lambda item: json.dumps(item, sort_keys=True), review.get("unresolved_threads", []))),
        "comments": sorted(map(lambda item: json.dumps(item, sort_keys=True), review.get("recent_affiliated_comments", []))),
        "checks": sorted((item["name"], item["state"]) for item in row.get("checks", [])),
    }
    signal = pr_signal(row)
    if signal in {"check_branch_update", "resolve_conflicts"} and row.get("base"):
        evidence["base"] = row["base"]
    return sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()


def tracked(row, managed):
    # Existing saved queues can still carry the old portfolio tiers.
    if not managed:
        return row["tier"] in {"active", "backburner"}
    return row.get("state") == "OPEN" and row["tier"] in {"active", "backburner", "tracked", "abandoned"}


def project(board, proposals, previous, now, holds=(), deferrals=None, *, managed=False):
    items = []
    deferrals = deferrals or {}
    focus = {r["repository"].casefold() for r in board.get("focus", {}).get("repositories", [])}
    held = set(holds)
    prior = {item["id"]: item for item in previous.get("items", [])}
    for row in board["pull_requests"]:
        tier = row["tier"]
        signal = live_signal = pr_signal(row)
        state, owner, action = PR_ACTIONS.get(
            signal, ("inspect", "contributor", "Inspect the latest evidence and identify the next blocker.")
        )
        repo = row["repository"].casefold()
        eligible = tracked(row, managed) and (
            repo in focus or (not managed and not focus)
        ) and not {repo, repo.split("/")[0], row["url"].casefold()} & held
        evidence = pr_evidence(row)
        comments = sorted(item["url"] for item in row.get("review", {}).get("recent_affiliated_comments", []))
        before = prior.get(row["url"], {})
        comment_action = bool(before) and bool(set(comments) - set(before.get("comments", comments)))
        if comments and (comment_action or before.get("signal") == "inspect_discussion"):
            if owner != "contributor":
                signal = "inspect_discussion"
                state, owner, action = ("discussion", "contributor",
                                        "Read the full discussion and triage the maintainer comment.")
        if not eligible:
            state = row["state"].lower() if tier == "terminal" else tier
            owner = "monitor"
            action = ("Record the terminal outcome; verify the merge commit when applicable."
                      if tier == "terminal" else "Observe only under the current queue policy.")
        deferred = deferrals.get(row["url"])
        if (eligible and deferred and deferred["head"] == row["head"]
                and deferred["signal"] == signal
                and deferred.get("fingerprint", evidence) == evidence):
            owner, action = "blocked", deferred["evidence"]
        items.append({"id": row["url"], "kind": "pull_request", "repository": row["repository"],
                      "state": state, "owner": owner, "next": action, "head": row["head"],
                      "merge_commit": row.get("merge_commit"), "base": row.get("base"),
                      "signal": signal, "tier": tier,
                      "evidence": evidence, "comments": comments, "runnable": eligible and owner == "contributor"})
        if signal == "inspect_discussion":
            items[-1]["discussion_gate"] = live_signal
    for item in proposals.values():
        state = item["state"]
        repo = item["repository"].casefold()
        allowed = repo in focus and repo not in holds and repo.split("/")[0] not in holds
        owner = "user" if state == "ready" else "contributor" if state in PROPOSAL else "monitor"
        action = PROPOSAL.get(state, "Follow the linked PR." if state == "published" else "Archive the proposal.")
        if not allowed and state in PROPOSAL:
            owner, action = "monitor", "Wait for the repository to enter focus."
        deferred = deferrals.get(item["id"], {})
        if allowed and state in PROPOSAL and deferred.get("proposal_state") == state:
            if deferred.get("transition_at") == item["history"][-1]["at"]:
                owner, action = "blocked", deferred["evidence"]
        items.append({**item, "kind": "proposal", "owner": owner, "next": action,
                      "runnable": allowed and state in PROPOSAL and owner == "contributor"})
    items.sort(key=lambda item: (not item["runnable"], item["kind"] != "pull_request"))
    changes = [{"id": item["id"], "from": prior.get(item["id"], {}).get("state"),
                "to": item["state"]} for item in items if item != prior.get(item["id"])]
    return {"observed_at": now, "items": items, "changes": changes}


def select_next(report, *, allow_publish=False):
    """Pick existing PR work first, then advance the most mature eligible proposal."""
    prs = []
    proposals = []
    for item in report["items"]:
        if item["kind"] == "pull_request":
            if item["runnable"]:
                prs.append(item)
            continue
        if item["runnable"] or (
            allow_publish and item["state"] == "ready" and item["owner"] == "user"
        ):
            proposals.append(item)
    if prs:
        return min(prs, key=lambda item: item["signal"] not in {"inspect_review_feedback", "inspect_discussion"})
    return max(proposals, key=lambda item: list(PROPOSAL).index(item["state"]), default=None)


def record(state, args, now):
    path = state / "proposals.json"
    proposals = read(path, {})
    current = proposals.get(args.id)
    new_reviews = getattr(args, "reviewed_reference", [])
    followup = False
    if current is None:
        if not args.id.startswith("proposal:") or args.status != "candidate" or not args.repository:
            raise ValueError("New proposals need a proposal: ID, repository and candidate status")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repository):
            raise ValueError("Expected a GitHub owner/repository")
        current = {"id": args.id, "repository": args.repository, "history": []}
        if args.issue:
            match = ISSUE_URL.fullmatch(args.issue)
            if not match or match[1].casefold() != args.repository.casefold():
                raise ValueError("Expected a same-repository GitHub issue URL")
            previous = [p for p in proposals.values() if p["state"] != "dropped"
                        and p.get("issue", "").casefold() == args.issue.casefold()]
            if previous:
                # Only reviewed, non-closing merges can precede another tracking issue item.
                if any(p["state"] != "published" or p.get("pr") not in new_reviews for p in previous):
                    raise ValueError("This issue already has a proposal")
                followup = True
            current["issue"] = args.issue
    elif args.repository or args.issue or args.status not in TRANSITIONS.get(current["state"], set()):
        raise ValueError("Invalid proposal transition")
    reviewed = current.get("reviewed_non_fixes", [])
    managed = (state / "campaign.json").exists()
    candidate = managed and args.status == "candidate" and not current["history"]
    if new_reviews:
        if (not followup and not candidate and args.status != "qualified") or not current.get("issue") or not args.evidence.strip():
            raise ValueError("Reviewed references require issue-backed qualification or follow-up evidence")
        reviewed = sorted(set(reviewed) | set(new_reviews))
    scope = (getattr(args, "scope_review", None) or "").strip()
    if managed and args.status == "verification" and current["state"] == "implementation" and not scope:
        raise ValueError("Review the minimal diff and regression controls with --scope-review")
    if scope and args.status != "verification":
        raise ValueError("Scope review belongs on the verification transition")
    if current.get("issue") and (followup or candidate or args.status in {"qualified", "implementation", "ready"}):
        coverage = issue_coverage(current["issue"], reviewed_non_fixes=reviewed)
        if coverage["route"] != "eligible":
            links = " ".join(coverage.get("related_prs", []))
            raise ValueError(f"Issue coverage blocks this transition: {coverage['reason']} {links}".rstrip())
    if new_reviews:
        current["reviewed_non_fixes"] = reviewed
    if args.status == "published":
        match = PR_URL.fullmatch(args.pr or "")
        if not match or match[1].casefold() != current["repository"].casefold():
            raise ValueError("Published proposals need a same-repository GitHub PR URL")
        if any(item.get("pr") == args.pr for item in proposals.values()):
            raise ValueError("This PR is already linked to a proposal")
        current["pr"] = args.pr
    elif args.pr:
        raise ValueError("A PR URL is only accepted on publication")
    current["history"].append({"at": now, "from": current.get("state"),
                               "to": args.status, "evidence": args.evidence})
    if scope:
        current["history"][-1]["scope_review"] = scope
    current["state"] = args.status
    proposals[args.id] = current
    from .campaign import mutation
    with mutation(state):
        write(path, proposals)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Local locks may create .next-steps.lock. Report updates save history on changes. "
               "No command here publishes to GitHub.",
    )
    parser.add_argument("state", type=Path, help="Campaign directory containing focus.json and queue.json")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, summary):
        return commands.add_parser(name, help=summary, description=summary)

    from . import upstream_brief
    upstream_brief.commands(command)
    command("refresh", "Local write under lock. Rebuild the next-step report and history.")
    command("published", "Local lock. List published PR URLs from proposals and receipts.")
    handoff = command("handoff", "GitHub read. Verify the PR, issue link and follow-up.")
    handoff_target = handoff.add_mutually_exclusive_group(required=True)
    handoff_target.add_argument("id", nargs="?", help="Verify one proposal")
    handoff_target.add_argument("--all", action="store_true", help="Audit all issue-backed published proposals")
    coverage = command("check-issue", "GitHub read. Check issue coverage and related PRs using local reviews.")
    coverage.add_argument("issue")
    next_step = command("next", "Local lock. Print the selected step as JSON without executing it.")
    next_step.add_argument("--allow-publish", action="store_true",
                           help="Include ready proposals in selection only. Grants no permission.")
    defer = command("defer", "Local write under lock. Defer a PR or proposal and refresh the report.")
    defer.add_argument("id")
    defer.add_argument("--evidence", required=True)
    clear = command("clear", "Local write under lock. Remove a deferral and refresh the report.")
    clear.add_argument("id")
    update = command("record", "Local write under lock. Update a proposal and refresh the report. Issue-backed "
                            "managed registration, qualification, implementation and readiness read GitHub.")
    update.add_argument("id")
    update.add_argument("status")
    update.add_argument("--scope-review", help="Why the diff is necessary and what was excluded")
    update.add_argument("--repository")
    update.add_argument("--issue", help="Same-repository GitHub issue URL for a new proposal")
    update.add_argument("--pr")
    update.add_argument("--evidence", required=True)
    update.add_argument("--reviewed-reference", action="append", default=[],
                        help="On campaign registration, qualification or follow-up, identify a merged PR that leaves this work unresolved")
    args = parser.parse_args()
    state = args.state
    now = datetime.now(timezone.utc).isoformat()
    try:
        if args.command in {"brief", "note"}:
            print(json.dumps(upstream_brief.run(args), separators=(",", ":")))
            return
        if args.command == "handoff":
            from . import upstream_handoff
            proposals = read(state / "proposals.json", {})
            if args.all:
                report = upstream_handoff.inspect_published(proposals.values())
                print(json.dumps(report))
                if report["errors"]:
                    raise SystemExit(1)
            else:
                print(json.dumps(upstream_handoff.inspect(proposals[args.id])))
            return
        if args.command == "check-issue":
            proposals = read(state / "proposals.json", {})
            reviewed = next((item.get("reviewed_non_fixes", []) for item in reversed(proposals.values())
                             if item.get("issue", "").casefold() == args.issue.casefold()
                             and item["state"] != "dropped"), [])
            coverage = issue_coverage(args.issue, reviewed_non_fixes=reviewed)
            print(json.dumps({"issue": args.issue, **coverage}))
            return
        with (state / ".next-steps.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            from .campaign import mutation
            if args.command in ("record", "defer", "clear"):
                with mutation(state):
                    pass  # Check ownership before any issue lookup. Recheck at commit.
            if args.command == "record":
                record(state, args, now)
            proposals = read(state / "proposals.json", {})
            if args.command == "published":
                urls = [item["pr"] for item in proposals.values() if item["state"] == "published"]
                urls.extend(published_urls(read(state / RECEIPT_FILE, {})))
                for url in dict.fromkeys(urls):
                    print(url)
                return
            output = state / "next-steps.json"
            board = read(state / "queue.json", {})
            path = state / "next-step-deferrals.json"
            deferrals = read(path, {})
            managed = (state / "campaign.json").exists()
            if args.command == "defer":
                row = next((row for row in board["pull_requests"] if row["url"] == args.id), None)
                proposal = proposals.get(args.id)
                details = {"at": now, "evidence": args.evidence}
                if row and tracked(row, managed):
                    current = next(item for item in project(board, {}, read(output, {}), now, managed=managed)["items"]
                                   if item["id"] == args.id)
                    details.update(head=current["head"], fingerprint=current["evidence"], signal=current["signal"])
                elif proposal and proposal["state"] in PROPOSAL:
                    details.update(proposal_state=proposal["state"], transition_at=proposal["history"][-1]["at"])
                else:
                    raise ValueError("Can only defer a tracked open PR or an unpublished proposal")
                deferrals[args.id] = details
                with mutation(state):
                    write(path, deferrals)
            elif args.command == "clear":
                deferrals.pop(args.id, None)
                with mutation(state):
                    write(path, deferrals)
            holds = hold_keys(read(state / "engagement-holds.json", []))
            report = project(board, proposals, read(output, {}), now, holds, deferrals, managed=managed)
            if args.command == "next":
                print(json.dumps(select_next(report, allow_publish=args.allow_publish)))
                return
            write(output, report)
            if report["changes"]:
                history = state / "next-step-history"
                history.mkdir(exist_ok=True)
                write(history / (now.replace(":", "") + ".json"), report)
            print(f"Next steps: {sum(item['runnable'] for item in report['items'])} runnable")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
