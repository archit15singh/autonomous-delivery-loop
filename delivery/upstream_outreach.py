"""Send an explicitly approved upstream outreach batch at most once."""

import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import re
from pathlib import Path

from .github import PR_URL, gh_json
from .upstream_ci import inspect_pr
from .upstream_holds import STANDING_PR_HOLD, hold_keys
from .upstream_next import read, write
from .upstream_reviewers import GATES, contact_allowed, gate, pages, pr_discussion, review_requested

MARKER = "<!-- delivery-proof-review-request -->"
COOLDOWN = timedelta(days=7)
MENTION = re.compile(r"(?<![\w@])@([a-z0-9-]+)", re.IGNORECASE)


def validate_batch(batch, holds, receipts, now):
    login = batch["login"].casefold()
    urls = batch["pull_requests"]
    if (batch["gate"] not in GATES or not urls or len(urls) != len(set(urls))
            or any(not PR_URL.fullmatch(url) for url in urls)):
        raise ValueError("Expected a supported gate and distinct GitHub PR URLs")
    if MENTION.findall(batch["body"]) != [batch["login"]]:
        raise ValueError("The approved comment must contain exactly one mention of its intended contact")
    for url in urls:
        repo = PR_URL.fullmatch(url)[1].casefold()
        if {url.casefold(), repo, repo.split("/")[0]} & holds:
            raise ValueError(f"Engagement hold applies to {url}")
    for receipt in receipts:
        previous = receipt["batch"]
        if set(urls) & set(previous["pull_requests"]):
            raise ValueError("At least one PR already has a recorded outreach attempt")
        if (previous["login"].casefold() == login
                and now - datetime.fromisoformat(receipt["at"]) < COOLDOWN):
            raise ValueError("Contact already has an outreach attempt within seven days")


def confirm_live(batch):
    for url in batch["pull_requests"]:
        repo, number = PR_URL.fullmatch(url).groups()
        endpoint = f"repos/{repo}/pulls/{number}"
        pr = gh_json("api", endpoint)
        current = inspect_pr(url, repo, number, review=True)
        if (current["state"] != "OPEN" or current["draft"]
                or current["head"] != batch["heads"][url]
                or gate(current) != batch["gate"]):
            raise ValueError(f"PR head or gate changed: {url}")
        if review_requested(endpoint, pr):
            raise ValueError(f"Review already requested: {url}")
        for row in pr_discussion(repo, number):
            body = row.get("body") or ""
            user = row.get("user") or {}
            if MARKER in body or (user.get("type") == "User" and MENTION.search(body)):
                raise ValueError(f"Existing outreach or human mention on {url}")


def check_recent_manual_outreach(batch, now):
    author = gh_json("api", "user")["login"]
    login = batch["login"].casefold()
    since = now - COOLDOWN
    query = f"is:pr commenter:{author} mentions:{login} updated:>={since.date()}"
    search = gh_json("api", "-X", "GET", "search/issues", "-f", f"q={query}", "-F", "per_page=100")
    if search["incomplete_results"] or search["total_count"] != len(search["items"]):
        raise ValueError("Could not verify all recent outreach before posting")
    for pr in search["items"]:
        repo = PR_URL.fullmatch(pr["html_url"])[1]
        for comment in pages(f"repos/{repo}/issues/{pr['number']}/comments"):
            sender = comment.get("user") or {}
            mentions = MENTION.findall(comment.get("body") or "")
            if (sender.get("login", "").casefold() == author.casefold()
                    and login in {mention.casefold() for mention in mentions}
                    and datetime.fromisoformat(comment["created_at"]) >= since):
                raise ValueError(f"Contact was already mentioned within seven days: {comment['html_url']}")


def send(state, batch):
    path = state / "outreach-receipts.json"
    with (state / ".reviewer-tag.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        holds = hold_keys(read(state / "engagement-holds.json", []))
        holds.add(STANDING_PR_HOLD)
        receipts = read(path, [])
        now = datetime.now(timezone.utc)
        validate_batch(batch, holds, receipts, now)
        coverage = read(state / "coverage.json", {})
        for url in batch["pull_requests"]:
            if not contact_allowed(coverage, url, batch["gate"], batch["login"]):
                raise ValueError(f"Repository contact policy does not support this request: {url}")
        check_recent_manual_outreach(batch, now)
        confirm_live(batch)
        receipt = {"at": now.isoformat(), "batch": batch, "state": "pending_confirmation"}
        receipts.append(receipt)
        write(path, receipts)

        repo, number = PR_URL.fullmatch(batch["pull_requests"][0]).groups()
        result = gh_json("api", "-X", "POST", f"repos/{repo}/issues/{number}/comments",
                         "-f", "body=" + batch["body"].rstrip() + "\n\n" + MARKER)
        receipt.update(state="posted", comment_url=result["html_url"])
        write(path, receipts)
        return receipt["comment_url"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("approved_batch", type=Path)
    args = parser.parse_args()
    try:
        print(send(args.state, read(args.approved_batch, {})))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
