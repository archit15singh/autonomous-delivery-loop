"""Read-only upstream priorities. A score never grants permission to act."""

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re

from .upstream_holds import hold_keys
from .work_intake import ISSUE_URL

CONFIG = "intake-priorities.json"
WEIGHTS = dict(reputation=25, ai_infrastructure=25, depth=20, acceptance=15,
               responsiveness=10, reproducibility=5)
TARGETS = dict(daily_merges=10, repositories=100, organizations=60, priority_merges=50,
               substantive_percent=75, max_repository_percent=10)


def cursor(row):
    stamp = datetime.fromisoformat(row["cursor"])
    if stamp.tzinfo is None:
        raise ValueError("Intake cursor requires a timezone")
    return stamp


def score(ratings):
    """Missing evidence earns no points. Keep the unknowns visible."""
    if ratings.keys() - WEIGHTS.keys():
        raise ValueError("Unknown priority factor")
    if any(type(n) is not int or not 0 <= n <= 5 for n in ratings.values()):
        raise ValueError("Ratings must be integers from 0 through 5")
    return sum(WEIGHTS[k] * v // 5 for k, v in ratings.items())


def priority(kind, depth):
    if kind in ("documentation", "other") or depth <= 2:
        return "fallback"
    return "substantial" if depth >= 4 else "standard"


def rank(focus, ledger, holds, portfolio):
    scope = [entry["repository"] for entry in focus["repositories"]]
    profiles = portfolio["repositories"]
    if (len(set(map(str.casefold, scope))) != len(scope)
            or set(scope) != set(profiles) or set(scope) != set(ledger)):
        raise ValueError("Expected one profile and coverage entry per focused repository")
    queues = {name: [] for name in ("discovery", "human_review", "watchlist", "autonomous")}
    for repo in scope:
        profile, row = profiles[repo], ledger[repo]
        lane = profile["lane"]
        if lane not in ("discovery", "human_review", "watchlist") or not profile["reason"].strip():
            raise ValueError(f"Missing eligibility decision for {repo}")
        ratings = profile["ratings"]
        if ratings.keys() != {"reputation", "ai_infrastructure"}:
            raise ValueError("Rate reputation and AI infrastructure for each repository")
        reason = profile["reason"]
        if {repo.casefold(), repo.split("/")[0].casefold()} & holds:
            lane, reason = "watchlist", "Engagement hold"
        elif lane != "watchlist" and row.get("publication_gate"):
            lane, reason = "human_review", row["publication_gate"]
        elif lane == "discovery" and row.get("next_owner") != "ADL":
            lane, reason = "watchlist", row.get("next_action") or "Await owner"
        queues[lane].append(dict(repository=repo, score=score(ratings), reason=reason))
    allowed = {r["repository"] for r in queues["discovery"]}
    for url, lead in portfolio.get("issues", {}).items():
        match = ISSUE_URL.fullmatch(url)
        if not match or match[1] not in profiles:
            raise ValueError(f"Issue outside portfolio: {url}")
        repo = match[1]
        if repo not in allowed or lead.get("eligible") is not True:
            continue
        ratings = profiles[repo]["ratings"] | lead["ratings"]
        if (lead["ratings"].keys() & profiles[repo]["ratings"].keys()
                or ratings.keys() != WEIGHTS.keys() or not lead["evidence"].strip()):
            raise ValueError(f"Need a complete evidence-backed assessment for {url}")
        points = score(ratings)
        if ratings["depth"] and ratings["acceptance"] and ratings["reproducibility"]:
            kind = lead.get("work_type", "unclassified")
            if kind not in ("implementation", "testing", "documentation", "other", "unclassified"):
                raise ValueError(f"Unknown work type for {url}")
            queues["autonomous"].append(dict(
                repository=repo, issue=url, score=points, ratings=ratings, evidence=lead["evidence"],
                work_type=kind, priority=priority(kind, ratings["depth"])))
    for rows in queues.values():
        rows.sort(key=lambda r: (-r["score"], cursor(ledger[r["repository"]]),
                                 r["repository"], r.get("issue", "")))
    # Stable sort preserves the six-factor score and rotation within each band.
    bands = ("substantial", "standard", "fallback")
    queues["autonomous"].sort(key=lambda row: bands.index(row["priority"]))
    return queues


def progress(focus, portfolio, audit):
    """Summarize a verified cutoff audit or preview. Never infer merges from CI."""
    profiles = portfolio["repositories"]
    repos = [row["repository"] for row in audit["repositories"]]
    if (len(set(repos)) != len(repos) or set(repos) != set(profiles)
            or set(repos) != {r["repository"] for r in focus["repositories"]}
            or audit["started_at"] != focus["started_at"] or audit["cutoff"] != focus["review_at"]):
        raise ValueError("Different campaign audit")
    start = datetime.fromisoformat(focus["started_at"])
    end = datetime.fromisoformat(focus["review_at"])
    observed = datetime.fromisoformat(audit["observed_at"])
    by_repo, daily, domains, orgs = Counter(), Counter(), Counter(), Counter()
    opened, merged = {}, set()
    priority = 0
    for row in audit["repositories"]:
        repo = row["repository"]
        profile = profiles[repo]
        for bucket in ("opened", "merged"):
            for pr in row[bucket]:
                url = pr["url"]
                if not re.fullmatch(r"https://github\.com/" + re.escape(repo) + r"/pull/[1-9]\d*", url, re.I):
                    raise ValueError("PR does not match its repository")
                if bucket == "opened":
                    opened[url] = repo
                    continue
                when = datetime.fromisoformat(pr["merged_at"])
                if not pr.get("commit") or not start <= when < min(end, observed):
                    raise ValueError(f"Unverified window merge: {url}")
                if url in merged:
                    continue
                merged.add(url)
                by_repo[repo] += 1
                orgs[profile["organization"]] += 1
                domains[profile["domain"]] += 1
                priority += profile.get("priority") is True
                daily[when.astimezone(end.tzinfo).date().isoformat()] += 1
    labels = portfolio.get("work_types", {})
    types = Counter(labels.get(url, "unclassified") for url in opened)
    # A code label alone says nothing about the depth of the delivered change.
    depths = portfolio.get("work_depths", {})
    assessed = {url for url in opened.keys() | merged
                if type(depths.get(url)) is int and 1 <= depths[url] <= 5}
    substantial = {url for url in assessed
                   if labels.get(url) in ("implementation", "testing") and depths[url] >= 4}

    def percent(n):
        return round(100 * n / len(opened), 2) if opened else None

    return dict(targets=TARGETS, preview=audit["preview"], observed_at=audit["observed_at"],
                opened=len(opened), merged=len(merged), repositories=len(by_repo),
                organizations=len(orgs), priority_merges=priority, daily_merges=daily,
                merges_by_domain=domains, merges_by_organization=orgs, merges_by_repository=by_repo,
                work_types=types, implementation_or_testing_percent=percent(types["implementation"] + types["testing"]),
                substantive_percent=percent(len(opened.keys() & substantial)),
                substantive_merges=len(merged & substantial),
                missing_depth=len((opened.keys() | merged) - assessed),
                above_concentration_target={r: percent(n) for r, n in Counter(opened.values()).items()
                                            if 100 * n > TARGETS["max_repository_percent"] * len(opened)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--audit", type=Path)
    args = parser.parse_args()

    def load(name):
        return json.loads((args.state / (name + ".json")).read_text())

    focus, portfolio = load("focus"), json.loads((args.state / CONFIG).read_text())
    queues = rank(focus, load("coverage"), hold_keys(load("engagement-holds")), portfolio)
    result = dict(weights=WEIGHTS, **queues)
    if args.audit:
        result["progress"] = progress(focus, portfolio, json.loads(args.audit.read_text()))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
