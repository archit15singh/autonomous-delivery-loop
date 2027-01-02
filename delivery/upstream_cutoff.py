"""Collect GitHub evidence for all repositories in the campaign window."""

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .github import gh_json
from .upstream_next import read, write


def split_search(query, count):
    # Split inclusive GitHub intervals at second precision. Open PRs may
    # predate the campaign, so partition those by their full creation history.
    terms = query.split()
    bounded = next((t for t in terms if t.startswith(("created:", "merged:")) and ".." in t), None)
    if bounded:
        terms.remove(bounded)
        field, interval = bounded.split(":", 1)
        start, end = map(datetime.fromisoformat, interval.split(".."))
    else:
        field = "created"
        start = datetime(1970, 1, 1, tzinfo=timezone.utc)
        end = datetime.now(timezone.utc).replace(microsecond=0)
    if start >= end:
        raise ValueError("GitHub search exceeds the limit within one second")
    second = timedelta(seconds=1)
    middle = start + second * ((end - start) // second // 2)
    rows = {}
    for lo, hi in ((start, middle), (middle + second, end)):
        interval = "..".join(dt.strftime("%Y-%m-%dT%H:%M:%SZ") for dt in (lo, hi))
        for row in search(" ".join(terms + [f"{field}:{interval}"])):
            rows[row["html_url"]] = row
    if len(rows) != count:
        raise ValueError("GitHub search changed across intervals. Reconcile again.")
    return rows.values()


def search(query):
    # Keep large public campaigns within GitHub query limits. Apply the
    # exact repository allowlist locally after verifying every author page.
    terms = query.split()
    scope = {t[5:].casefold() for t in terms if t.startswith("repo:")}
    if len(scope) > 10:
        query = " ".join(t for t in terms if not t.startswith("repo:")) + " is:public"
    args = ["api", "-X", "GET", "search/issues", "-f", f"q={query}", "-F", "per_page=100"]
    first = gh_json(*args)
    count = first["total_count"]
    if first["incomplete_results"]:
        raise ValueError("Incomplete GitHub search")
    if count > 1000:
        results = split_search(query, count)
    else:
        pages = [first]
        for page in range(2, (count + 99) // 100 + 1):
            pages.append(gh_json(*args, "-F", f"page={page}"))
        rows = {row["html_url"]: row for p in pages for row in p["items"]}
        if len(rows) != count or any(p["incomplete_results"] or p["total_count"] != count for p in pages):
            raise ValueError("GitHub search changed or was incomplete. Reconcile again.")
        results = rows.values()
    if len(scope) > 10:
        return [r for r in results
                if r["repository_url"].split("/repos/", 1)[1].casefold() in scope]
    return results


def audit(focus, author, now, *, preview=False):
    start = datetime.fromisoformat(focus["started_at"])
    cutoff = datetime.fromisoformat(focus["review_at"])
    if not preview and now < cutoff:
        raise ValueError("Campaign cutoff has not occurred")
    end = min(cutoff, now) - timedelta(seconds=1)
    interval = "..".join(dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") for dt in (start, end))
    repos = {entry["repository"].casefold(): {"repository": entry["repository"], "opened": [],
                                             "merged": [], "open_at_scan": []}
             for entry in focus["repositories"]}
    scope = " ".join("repo:" + entry["repository"] for entry in repos.values())
    query = f"is:pr author:{author} {scope}"
    for bucket, qualifier in (("opened", f"created:{interval}"), ("merged", f"merged:{interval}"),
                              ("open_at_scan", "is:open")):
        for row in search(f"{query} {qualifier}"):
            repo = row["repository_url"].split("/repos/", 1)[1]
            item = {"url": row["html_url"], "number": row["number"], "title": row["title"]}
            if bucket == "merged":
                detail = gh_json("api", f"repos/{repo}/pulls/{row['number']}")
                merged_at = datetime.fromisoformat(detail["merged_at"])
                if not start <= merged_at < min(cutoff, now) or not detail["merge_commit_sha"]:
                    raise ValueError(f"Unverified merge {item['url']}")
                item.update(merged_at=detail["merged_at"], commit=detail["merge_commit_sha"],
                            merged_by=detail["merged_by"]["login"])
            repos[repo.casefold()][bucket].append(item)
    return {"observed_at": now.isoformat(), "preview": preview, "started_at": focus["started_at"],
            "cutoff": focus["review_at"], "repositories": list(repos.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--author", required=True)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    report = audit(read(args.state / "focus.json", {}), args.author, datetime.now(timezone.utc),
                   preview=args.preview)
    name = "cutoff-preview.json" if args.preview else "cutoff-github.json"
    write(args.state / name, report)


if __name__ == "__main__":
    main()
