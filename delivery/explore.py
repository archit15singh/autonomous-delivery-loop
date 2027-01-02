"""Find public issues outside the campaign. Read-only, no enrollment or dispatch."""

import argparse
import json
from pathlib import Path
import re

from .portfolio import CONFIG, from_state, preference, priority, score, WEIGHTS
from .github import gh_json
from .upstream_holds import hold_keys
from .work_intake import ISSUE_URL


def discover(queries, excluded, page=1):
    if not 1 <= page <= 10:
        raise ValueError("GitHub exposes 1,000 search results. Narrow the date range or topic.")
    leads = {}
    searches = []
    for terms in queries:
        if not terms.strip() or re.search(r"(?:^|\s)OR(?:\s|$)|(?i:\b(is|type|state|visibility):)", terms):
            raise ValueError("Use separate positive searches. Public open issue filters are supplied.")
        query = "is:public is:issue is:open archived:false no:assignee -linked:pr " + terms
        result = gh_json("api", "-X", "GET", "search/issues", "-f", "q=" + query,
                         "-f", "sort=updated", "-F", "per_page=100", "-F", f"page={page}")
        total = result["total_count"]
        searches.append(dict(query=terms, total=total, incomplete=result["incomplete_results"],
                             next_page=page + 1 if page * 100 < min(total, 1000) else None,
                             narrow_search=total > 1000 or result["incomplete_results"]))
        for row in result["items"]:
            url = row["html_url"]
            match = ISSUE_URL.fullmatch(url)
            if (not match or row["state"] != "open" or row["locked"] or row["assignees"]
                    or "pull_request" in row):
                continue
            repo = match[1].casefold()
            if {repo, repo.split("/")[0], url.casefold()} & excluded:
                continue
            labels = {label["name"].casefold() for label in row["labels"]}
            if labels & {"duplicate", "invalid", "wontfix"}:
                continue
            leads[url.casefold()] = dict(
                issue=url, title=row["title"], updated=row["updated_at"],
                invited=bool(labels & {"help wanted", "contributions welcome", "contributions-welcome"}),
                example=bool(re.search(r"(?i)reproduc|expected behavior|code sample|```", row["body"] or "")))
    rows = sorted(leads.values(), key=lambda r: (r["invited"], r["example"], r["updated"]), reverse=True)
    return dict(searches=searches, opportunities=rows)


def compare(assessments, excluded, existing):
    """Compare reviewed leads without making them eligible for the worker queue."""
    rows = [dict(row, tracked=True) for row in existing]
    for url, item in assessments.items():
        match = ISSUE_URL.fullmatch(url)
        if not match:
            raise ValueError("Expected a GitHub issue URL")
        repo = match[1].casefold()
        if {repo, repo.split("/")[0], url.casefold()} & excluded:
            continue
        ratings = item["ratings"]
        if ratings.keys() != WEIGHTS.keys() or not item["evidence"].strip():
            raise ValueError(f"Need all six ratings and evidence for {url}")
        points = score(ratings)
        if min(ratings[k] for k in ("acceptance", "depth", "reproducibility")) > 0:
            kind = item["work_type"]
            if kind not in ("implementation", "testing", "documentation", "other"):
                raise ValueError("Unknown work type")
            rows.append(dict(issue=url, repository=match[1], tracked=False, ratings=ratings,
                             score=points, evidence=item["evidence"], work_type=kind,
                             priority=priority(kind, ratings["depth"]), estimated_minutes=item.get("estimated_minutes"),
                             test_evidence=item.get("test_evidence", "").strip()))
    return sorted(rows, key=preference)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--query", action="append", help="GitHub issue search terms. Repeat for distinct searches.")
    mode.add_argument("--compare", type=Path, help="Reviewed outside issues keyed by URL")
    parser.add_argument("--page", type=int, default=1, help="Read one GitHub search page per query")
    args = parser.parse_args()

    def read(name):
        return json.loads((args.state / name).read_text())

    focus = read("focus.json")
    holds = hold_keys(read("engagement-holds.json"))
    excluded = holds | {r["repository"].casefold() for r in focus["repositories"]}
    if args.query:
        result = discover(args.query, excluded, args.page)
    else:
        queues, _ = from_state(args.state, focus, read("coverage.json"), holds, read(CONFIG))
        result = dict(opportunities=compare(json.loads(args.compare.read_text()), excluded, queues["autonomous"]))
    print(json.dumps(dict(research_only=True, **result), indent=2))


if __name__ == "__main__":
    main()
