"""Rank contribution targets from observed merge and reviewer activity."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .github import LOOKUP_ERRORS, gh_json


SEARCH = """
query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: 25, after: $cursor) {
    issueCount pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest {
      id url mergedAt number repository { nameWithOwner }
      reviews(first: 30) {
        pageInfo { hasNextPage }
        nodes { author { __typename login } submittedAt state }
      }
    } }
  }
}
"""


def discover(author):
    found = {}
    args = ["api", "graphql", "-f", f"query={SEARCH}",
            "-f", f"q=is:pr is:merged author:{author}"]
    cursor = []
    while True:
        search = gh_json(*args, *cursor)["data"]["search"]
        if search["issueCount"] > 1000:
            raise ValueError("GitHub search cannot fully enumerate this account")
        found.update((item["id"], item) for item in search["nodes"] if item)
        info = search["pageInfo"]
        if not info["hasNextPage"]:
            if len(found) != search["issueCount"]:
                raise ValueError("Merged PR inventory changed during pagination. Retry the scan.")
            return list(found.values())
        cursor = ["-f", f"cursor={info['endCursor']}"]


def review_evidence(item, author):
    connection = item["reviews"]
    if connection["pageInfo"]["hasNextPage"]:
        repo = item["repository"]["nameWithOwner"]
        pages = gh_json("api", "--paginate", "--slurp",
                        f"repos/{repo}/pulls/{item['number']}/reviews?per_page=100")
    else:
        pages = [[{
            "user": {"type": review["author"]["__typename"], "login": review["author"]["login"]}
            if review["author"] else None,
            "submitted_at": review["submittedAt"], "state": review["state"],
        } for review in connection["nodes"] if review]]
    people = Counter()
    for page in pages:
        for review in page:
            user = review.get("user") or {}
            login = user.get("login")
            if (user.get("type") == "User" and login and login.casefold() != author.casefold()
                    and review.get("submitted_at") and review["state"] != "PENDING"):
                people[login] += 1
    return people


def activity(repo, cutoff):
    closed = gh_json("api", f"repos/{repo}/pulls?state=closed&sort=updated&direction=desc&per_page=100")
    merges = sum((item.get("merged_at") or "") >= cutoff for item in closed)
    complete = len(closed) < 100 or closed[-1]["updated_at"] < cutoff
    return merges, complete


def learn(author, days, holds):
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    repos = defaultdict(list)
    excluded = Counter()
    for item in discover(author):
        repo = item["repository"]["nameWithOwner"]
        owner = repo.split("/", 1)[0]
        if owner.casefold() == author.casefold() or holds.intersection(
                (repo.casefold(), owner.casefold())):
            excluded[repo] += 1
        else:
            repos[repo].append(item)

    rows = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        activity_jobs = {repo: pool.submit(activity, repo, cutoff) for repo in repos}
        review_jobs = {item["id"]: pool.submit(review_evidence, item, author)
                       for items in repos.values() for item in items}
        for repo, items in repos.items():
            reviewers = Counter()
            traces = []
            errors = []
            for item in items:
                trace = {"url": item["url"], "merged_at": item["mergedAt"]}
                try:
                    reviews = review_jobs[item["id"]].result()
                    trace["reviewers"] = dict(reviews)
                    reviewers.update(reviews)
                except LOOKUP_ERRORS:
                    errors.append(item["url"])
                traces.append(trace)
            try:
                active, complete = activity_jobs[repo].result()
            except LOOKUP_ERRORS:
                active, complete = None, False
                errors.append(f"https://github.com/{repo}/pulls")
            recent = [trace for trace in traces if (trace["merged_at"] or "") >= cutoff]
            rows.append({
                "repository": repo, "merged": len(items), "recent_merged": len(recent),
                "recent_reviewed_merges": sum(bool(trace.get("reviewers")) for trace in recent),
                "reviewed_merges": sum(bool(trace.get("reviewers")) for trace in traces),
                "human_reviews": reviewers.total(), "reviewers": dict(reviewers.most_common()),
                "recent_repository_merges": active, "activity_count_complete": complete,
                "pull_requests": traces, "errors": errors,
            })
    rows.sort(key=lambda row: (-row["recent_reviewed_merges"], -row["recent_merged"],
                              -row["reviewed_merges"], -(row["recent_repository_merges"] or 0),
                              row["repository"].casefold()))
    return {"author": author, "observed_at": now.isoformat(), "window_days": days,
            "discovered": sum(excluded.values()) + sum(map(len, repos.values())),
            "excluded": dict(excluded), "repositories": rows}
