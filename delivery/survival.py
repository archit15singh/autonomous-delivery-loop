"""Report file-level survival at 30, 60 and 90 days from a GitHub cutoff audit."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from .github import LOOKUP_ERRORS, PR_URL, gh_json


def paths(files):
    return {path for f in files for path in (f["filename"], f.get("previous_filename")) if path}


def original(repo, item):
    match = PR_URL.fullmatch(item["url"])
    if not match or match[1].casefold() != repo.casefold() or not re.fullmatch("[0-9a-f]{40}", item["commit"]):
        raise ValueError("Invalid audit identity")
    endpoint = f"repos/{repo}/pulls/{match[2]}"
    detail = gh_json("api", endpoint)
    if detail["merged_at"] != item["merged_at"] or detail["merge_commit_sha"] != item["commit"]:
        raise ValueError("Merge does not match audit")
    files = gh_json("api", endpoint + "/files?per_page=100")
    if not files or len(files) != detail["changed_files"]:
        raise ValueError("Incomplete PR file list")
    return detail["base"]["ref"], paths(files)


def measure(repo, sha, when, branch, changed):
    until = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tips = gh_json("api", "-X", "GET", f"repos/{repo}/commits", "-f", f"sha={branch}",
                   "-f", f"until={until}", "-f", "per_page=1")
    if not tips:
        raise ValueError("No historical commit")
    tip = tips[0]["sha"]
    diff = gh_json("api", f"repos/{repo}/compare/{sha}...{tip}?per_page=1")
    if diff["status"] not in ("ahead", "identical") or len(diff["files"]) >= 300:
        raise ValueError("History diverged or diff may be truncated")
    return dict(status="touched" if paths(diff["files"]) & changed else "unchanged",
                branch=branch, commit=sha, compared_to=tip)


def report(audit, now):
    rows = []
    counts = {days: Counter() for days in (30, 60, 90)}
    for repo in audit["repositories"]:
        for item in repo["merged"]:
            merged = datetime.fromisoformat(item["merged_at"])
            source = None
            for days, totals in counts.items():
                when = merged + timedelta(days=days)
                result = {"status": "immature"}
                if when <= now:
                    try:
                        source = source or original(repo["repository"], item)
                        result = measure(repo["repository"], item["commit"], when, *source)
                    except LOOKUP_ERRORS as exc:
                        result = dict(status="unknown", reason=str(exc) if type(exc) is ValueError
                                      else type(exc).__name__)
                totals[result["status"]] += 1
                rows.append(dict(url=item["url"], days=days, milestone=when.isoformat(), **result))
    return dict(observed_at=now.isoformat(), counts=counts, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(json.loads(args.audit.read_text()), datetime.now(timezone.utc)), indent=2))
