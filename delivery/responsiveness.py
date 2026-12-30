"""Intake evidence from the existing observer. Never changes PR follow-up."""
from collections import defaultdict
from datetime import datetime, timedelta


def next_opening(queue):
    """After two openings in an hour, spend remaining time on follow-up and proof."""
    now = datetime.fromisoformat(queue["observed_at"])
    recent = sorted(datetime.fromisoformat(r["created_at"]) for r in queue["pull_requests"]
                    if r.get("created_at") and now - timedelta(hours=1) < datetime.fromisoformat(r["created_at"]) <= now)
    return (recent[-2] + timedelta(hours=1)).isoformat() if len(recent) >= 2 else None


def signals(queue, paths, learning, checkpoint, rejections=None, author=""):
    rejections = rejections or {}
    now = datetime.fromisoformat(queue["observed_at"])
    complete = (paths.get("queue_observed_at") == queue["observed_at"]
                and not paths.get("errors") and not paths.get("discovery_error"))
    current = {p["url"]: p for p in paths.get("pull_requests", []) if complete and p.get("evidence_current")}
    groups = defaultdict(list)
    for row in queue["pull_requests"]:
        groups[row["repository"].casefold()].append(row)
    history = {r["repository"].casefold(): r["recent_reviewed_merges"]
               for r in learning.get("repositories", []) if not r.get("errors")}
    result = {}
    for repo in groups.keys() | history.keys():
        replies = sampled = unanswered = 0
        closed = []
        for row in groups[repo]:
            if row["state"] == "CLOSED":
                closed.append(row["url"])
            if not row.get("created_at"):
                continue
            deadline = datetime.fromisoformat(row["created_at"]) + timedelta(hours=72)
            if deadline > now:
                continue
            if (row["state"] == "MERGED" and row.get("merged_at") and row.get("merge_commit")
                    and author and row.get("merged_by") and row["merged_by"].casefold() != author.casefold()):
                sampled += 1
                replies += datetime.fromisoformat(row["merged_at"]) <= deadline
                continue
            path = current.get(row["url"])
            if row["state"] != "OPEN" or not path or path["head"] != row["head"]:
                continue
            people = {x["participant"] for x in path["feedback"]}
            times = [x.get("at") for x in path["feedback"] if x["participant"] == "maintainer"]
            if "unknown" in people or not all(times):
                continue
            sampled += 1
            replies += any(datetime.fromisoformat(t) <= deadline for t in times)
            unanswered += not people.intersection({"human", "maintainer"})
        lessons = [r["lesson"] for r in checkpoint.get("review_history", [])
                   if r["pr"].casefold().startswith(f"https://github.com/{repo}/pull/")]
        lessons.extend(rejections[url] for url in closed if rejections.get(url))
        result[repo] = dict(sampled=sampled, response_percent=round(100 * replies / sampled) if sampled else None,
                            unanswered=unanswered, reviewed_merges=history.get(repo, 0),
                            needs_review=[url for url in closed if not rejections.get(url)],
                            lessons=list(dict.fromkeys(reversed(lessons)))[:3])
    return result
