"""Intake evidence from the existing observer. Never changes PR follow-up."""
from collections import defaultdict
from datetime import datetime, timedelta


def response_history(queue, paths, previous=None):
    """Keep first response evidence separately from revision-specific review."""
    previous = paths if previous is None else previous
    tracked = {r["url"]: r for r in queue.get("pull_requests", [])}
    history = {url: dict(entry) for url, entry in previous.get("responses", {}).items() if url in tracked}

    def observe(url, item):
        at = item.get("sent_at") or item.get("at")
        if url not in tracked or item.get("participant") != "maintainer" or not at:
            return
        entry = history.setdefault(url, {})
        if not entry.get("first") or datetime.fromisoformat(at) < datetime.fromisoformat(entry["first"]):
            entry.update(first=at, source=item.get("url"))

    # Legacy reports can establish a positive, never absence from a bounded list.
    if ("responses" not in previous and not previous.get("errors") and not previous.get("discovery_error")
            and (previous is not paths or paths.get("queue_observed_at") == queue.get("observed_at"))):
        for item in previous.get("recent_feedback", []):
            observe(item.get("pr"), item)
    if (paths.get("queue_observed_at") != queue.get("observed_at")
            or paths.get("errors") or paths.get("discovery_error")):
        return history

    for path in paths.get("pull_requests", []):
        url = path["url"]
        row = tracked.get(url)
        if not row or row["state"] != "OPEN" or not path.get("evidence_current") or path.get("head") != row.get("head"):
            continue
        for item in path["feedback"]:
            observe(url, item)
        if all(x.get("participant") != "unknown" and
               (x.get("participant") != "maintainer" or x.get("sent_at") or x.get("at"))
               for x in path["feedback"]):
            history.setdefault(url, {})["through"] = queue["observed_at"]
    return history


def signals(queue, paths, learning, checkpoint, rejections=None, author=""):
    rejections = rejections or {}
    now = datetime.fromisoformat(queue["observed_at"])
    complete = (paths.get("queue_observed_at") == queue["observed_at"]
                and not paths.get("errors") and not paths.get("discovery_error"))
    current = {p["url"]: p for p in paths.get("pull_requests", []) if complete and p.get("evidence_current")}
    history_by_pr = response_history(queue, paths)
    groups = defaultdict(list)
    for row in queue["pull_requests"]:
        groups[row["repository"].casefold()].append(row)
    history = {r["repository"].casefold(): r["recent_reviewed_merges"]
               for r in learning.get("repositories", []) if not r.get("errors")}
    result = {}
    for repo in groups.keys() | history.keys():
        replies = sampled = unanswered = unknown = 0
        closed = []
        for row in groups[repo]:
            if row["state"] == "CLOSED":
                closed.append(row["url"])
            if not row.get("created_at"):
                continue
            deadline = datetime.fromisoformat(row["created_at"]) + timedelta(hours=72)
            if deadline > now:
                continue
            evidence = history_by_pr.get(row["url"], {})
            early = bool(evidence.get("first") and datetime.fromisoformat(evidence["first"]) <= deadline)
            if (row["state"] == "MERGED" and row.get("merged_at") and row.get("merge_commit")
                    and author and row.get("merged_by") and row["merged_by"].casefold() != author.casefold()):
                if early or datetime.fromisoformat(row["merged_at"]) <= deadline:
                    replies += 1
                elif not evidence.get("through") or datetime.fromisoformat(evidence["through"]) < deadline:
                    unknown += 1
                    continue
                sampled += 1
                continue
            path = current.get(row["url"])
            if row["state"] != "OPEN" or not path or path["head"] != row["head"]:
                continue
            people = {x["participant"] for x in path["feedback"]}
            times = [x.get("at") for x in path["feedback"] if x["participant"] == "maintainer"]
            if "unknown" in people or not all(times):
                continue
            sampled += 1
            replies += early
            unanswered += not people.intersection({"human", "maintainer"})
        lessons = [r["lesson"] for r in checkpoint.get("review_history", [])
                   if r["pr"].casefold().startswith(f"https://github.com/{repo}/pull/")]
        lessons.extend(rejections[url] for url in closed if rejections.get(url))
        result[repo] = dict(sampled=sampled, unknown=unknown, response_percent=round(100 * replies / sampled) if sampled else None,
                            unanswered=unanswered, reviewed_merges=history.get(repo, 0),
                            needs_review=[url for url in closed if not rejections.get(url)],
                            lessons=list(dict.fromkeys(reversed(lessons)))[:3])
    return result
