"""Read-only upstream priorities. A score never grants permission to act."""

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re

from .contribution_policy import SUBMISSION, restriction
from .responsiveness import signals
from .upstream_holds import hold_keys
from .work_intake import ISSUE_URL

CONFIG = "intake-priorities.json"
WEIGHTS = dict(reputation=15, ai_infrastructure=15, depth=20, acceptance=25,
               responsiveness=15, reproducibility=10)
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


# Stable sort preserves the six-factor score and rotation within each band.
def preference(row):
    bands = ("substantial", "standard", "fallback")
    facts = row.get("history", {})
    response = facts.get("response_percent")
    minutes = row.get("estimated_minutes")
    if minutes is not None and (type(minutes) is not int or minutes <= 0):
        raise ValueError("Expected positive estimated_minutes")
    return (bands.index(row.get("priority", "standard")),
            not (row.get("work_type") in ("implementation", "testing") and bool(row.get("test_evidence"))),
            -row["score"], facts.get("reviewed_merges", 0) < 2,
            minutes or 60,
            -(response if response is not None and facts.get("sampled", 0) >= 2 else 50))


def rank(focus, ledger, holds, portfolio, evidence=None):
    evidence = evidence or {}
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
        elif lane != "watchlist" and (gate := restriction(row, *SUBMISSION)):
            lane, reason = "human_review", gate
        elif lane == "discovery" and row.get("next_owner") != "ADL":
            lane, reason = "watchlist", row.get("next_action") or "Await owner"
        facts = evidence.get(repo.casefold(), {})
        if lane == "discovery" and facts.get("unanswered", 0) >= 2:
            lane, reason = "cooldown", "Two or more unanswered PRs aged at least 72 hours"
        record = dict(repository=repo, score=score(ratings), reason=reason)
        if facts:
            record["history"] = facts
        queues.setdefault(lane, []).append(record)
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
        facts = evidence.get(repo.casefold(), {})
        if facts.get("response_percent") is not None and facts.get("sampled", 0) >= 2:
            ratings["responsiveness"] = round(facts["response_percent"] / 20)
        points = score(ratings)
        if ratings["depth"] and ratings["acceptance"] and ratings["reproducibility"]:
            kind = lead.get("work_type", "unclassified")
            if kind not in ("implementation", "testing", "documentation", "other", "unclassified"):
                raise ValueError(f"Unknown work type for {url}")
            queues["autonomous"].append(dict(
                repository=repo, issue=url, score=points, ratings=ratings, evidence=lead["evidence"],
                history=facts, test_evidence=lead.get("test_evidence", "").strip(),
                estimated_minutes=lead.get("estimated_minutes"),
                work_type=kind, priority=priority(kind, ratings["depth"])))
    for rows in queues.values():
        rows.sort(key=lambda r: (-r["score"], cursor(ledger[r["repository"]]),
                                 r["repository"], r.get("issue", "")))
    for lane in ("discovery", "autonomous"):
        queues[lane].sort(key=preference)
    if "tier_sizes" in portfolio:
        assign_tiers(queues, portfolio["tier_sizes"], profiles, ledger,
                     portfolio.get("preferred_organizations", []))
    return queues


def tier_sizes(sizes, count):
    """Keep the first two target sizes and let the monitoring tier absorb growth."""
    if (not isinstance(sizes, list) or len(sizes) != 3
            or any(type(n) is not int or n <= 0 for n in sizes)
            or sum(sizes) > count):
        raise ValueError("Expected three positive tier sizes within the portfolio")
    return [*sizes[:2], count - sum(sizes[:2])]


def assign_tiers(queues, sizes, profiles, ledger, preferred=()):
    """Reserve active slots for qualified leads, then open discovery. Never change gates."""
    sizes = tier_sizes(sizes, len(profiles))
    # The first lead per repository has its strongest evidence-backed score.
    order = dict.fromkeys(row["repository"] for row in queues["autonomous"])
    if not isinstance(preferred, (list, tuple)) or not all(isinstance(x, str) for x in preferred):
        raise ValueError("Expected a list of preferred organization names")
    # Stable sort retains cursor order when both tie-breakers match.
    discovery = sorted(queues["discovery"], key=lambda row: (
        -row["score"], row.get("history", {}).get("reviewed_merges", 0) < 2,
        profiles[row["repository"]].get("organization") not in preferred,
        -profiles[row["repository"]].get("outside_merges_sampled", 0)))
    order.update(dict.fromkeys(row["repository"] for row in discovery))
    priority = list(order)[:sizes[0]]
    # Keep existing PR follow-up in the active pool even when new intake is gated.
    active = dict.fromkeys(priority)
    for lane in ("watchlist", "human_review", "cooldown"):
        active.update(dict.fromkeys(row["repository"] for row in queues.get(lane, [])
                                    if ledger[row["repository"]].get("open_prs")))
    active.update(order)
    active.update(dict.fromkeys(profiles))
    tiers = {repo: 1 if i < sizes[0] else 2 if i < sum(sizes[:2]) else 3
             for i, repo in enumerate(active)}
    positions = {repo: i for i, repo in enumerate(active)}
    for lane, rows in queues.items():
        for row in rows:
            row["tier"] = tiers[row["repository"]]
        if lane == "discovery":
            rows.sort(key=lambda r: positions[r["repository"]])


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
                domains[profile.get("portfolio_domain", profile["domain"])] += 1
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


def intake(focus, ledger, holds, portfolio, queue, paths, learning, checkpoint):
    evidence = signals(queue, paths or {}, learning, checkpoint, portfolio.get("rejections"),
                       focus.get("author", "")) if queue else {}
    queues = rank(focus, ledger, holds, portfolio, evidence)
    return queues, None  # Retain the nullable next_opening field for existing clients.


def from_state(state, focus, ledger, holds, portfolio):
    paths = (state / (n + ".json") for n in ("queue", "merge-paths", "merged-learning", "agent-pass"))
    return intake(focus, ledger, holds, portfolio,
                  *(json.loads(p.read_text()) if p.exists() else {} for p in paths))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--audit", type=Path)
    args = parser.parse_args()

    def load(name):
        return json.loads((args.state / (name + ".json")).read_text())

    focus, portfolio = load("focus"), json.loads((args.state / CONFIG).read_text())
    queues, due = from_state(args.state, focus, load("coverage"), hold_keys(load("engagement-holds")), portfolio)
    result = dict(weights=WEIGHTS, next_opening=due, **queues)
    if args.audit:
        result["progress"] = progress(focus, portfolio, json.loads(args.audit.read_text()))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
