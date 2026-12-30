"""Classify the frozen upstream portfolio without changing GitHub PRs."""

import csv
from datetime import datetime, timezone
import json
from math import log10
from pathlib import Path
from tempfile import NamedTemporaryFile

from .github import PR_URL, gh_json
from .upstream_holds import hold_keys


def repository_reputation(roster):
    repositories = sorted({PR_URL.fullmatch(url)[1].casefold() for url in roster})
    result = {}
    for offset in range(0, len(repositories), 40):
        batch = repositories[offset:offset + 40]
        fields = []
        for index, repository in enumerate(batch):
            owner, name = map(json.dumps, repository.split("/"))
            fields.append(f"r{index}: repository(owner: {owner}, name: {name}) {{ stargazerCount }}")
        data = gh_json("api", "graphql", "-f", "query={" + " ".join(fields) + "}")["data"]
        for index, repository in enumerate(batch):
            result[repository] = data[f"r{index}"]["stargazerCount"]
    return result


def build_queue(board, roster, priorities, learning, holds, previous, reputation, focus=None, *, managed=False):
    indexed = {row["url"]: row for row in board}
    if set(indexed) != set(roster) or len(indexed) != len(board):
        raise ValueError("Expected exactly one current board entry per frozen PR")
    evidence = {row["repository"].casefold(): row for row in learning["repositories"]
                if not row["errors"]}
    candidates, parked = [], []
    for url in roster:
        row = indexed[url]
        repo = PR_URL.fullmatch(url)[1]
        key = repo.casefold()
        record = {
            "url": url, "repository": repo, "title": row.get("title"), "head": row.get("head"),
            "state": row.get("state"), "ci_action": row.get("action"),
            "base": (row.get("review") or {}).get("base_tip"),
            "updated_at": row.get("updated_at"),
            "created_at": row.get("created_at"),
            "merged_at": row.get("merged_at"), "merged_by": row.get("merged_by"),
            "review": row.get("review", {}),
            "checks": row.get("signals", []),
            "merge_commit": row.get("merge_commit"),
        }
        if not managed:
            priority = priorities.get(key, {})
            learned = evidence.get(key, {})
            stars = reputation.get(key, 0)
            career = int(priority.get("career") or 3)
            depth = int(priority.get("depth") or 3)
            roi = int(priority.get("estimated_roi") or 0)
            reviewed = learned.get("recent_reviewed_merges", 0)
            score = round(4 * career + 3 * depth + 5 * log10(stars + 1) + 2 * min(reviewed, 5), 2)
            record["priority"] = dict(score=score, stars=stars, career=career, depth=depth,
                                      has_manual_rating=bool(priority), roi=roi, recent_reviewed_merges=reviewed)
        if row.get("state") in {"MERGED", "CLOSED"}:
            record.update(tier="terminal", reason=row["state"])
        elif {url.casefold(), key, key.split("/")[0]} & holds:
            record.update(tier="held", reason="Standing engagement or scope hold")
        elif (row.get("state") != "OPEN" or row.get("action") == "lookup_failed"
                or record["review"].get("action") == "lookup_failed"):
            raise ValueError(f"Refresh incomplete PR evidence before re-ranking: {url}")
        elif managed:
            record.update(tier="tracked", reason="Open PR. Consult the campaign brief.")
        else:
            candidates.append(record)
            continue
        parked.append(record)

    candidates.sort(key=lambda row: (-row["priority"]["score"], -row["priority"]["roi"],
                                     row["url"].casefold()))
    now = datetime.now(timezone.utc)
    focus_order = {entry["repository"].casefold(): rank
                   for rank, entry in enumerate(focus["repositories"])} if focus else {}
    if focus_order:
        candidates.sort(key=lambda row: focus_order.get(row["repository"].casefold(), len(focus_order)))
    active = reserve = 0
    for index, row in enumerate(candidates):
        in_focus = not focus or row["repository"].casefold() in focus_order
        if in_focus and active < 10:
            active += 1
            tier, reason = "active", "Within the first ten ranked eligible PRs"
        elif reserve < 20:
            reserve += 1
            tier, reason = "backburner", "Monitor for changes"
            if not in_focus:
                reason = "Outside the seven-day focus. Monitor and reconsider at review."
        else:
            tier, reason = "abandoned", "Outside both queues. Retained locally for history and reconsideration."
        row.update(tier=tier, reason=reason, rank=index + 1)

    records = candidates + parked
    prior = {row["url"]: row for row in previous.get("pull_requests", [])}
    changes = [{"url": row["url"], "from": prior.get(row["url"], {}).get("tier"),
                "to": row["tier"]} for row in records if row != prior.get(row["url"])]
    report = {"observed_at": now.isoformat(), "pull_requests": records, "changes": changes}
    if focus:
        review_due = now >= datetime.fromisoformat(focus["review_at"])
        repositories = []
        for entry in focus["repositories"]:
            match = [row for row in records if row["repository"].casefold() == entry["repository"].casefold()]
            repositories.append({**entry, "active_prs": [row["url"] for row in match if row["tier"] == "active"],
                                 "tracked_prs": [{"url": row["url"], "state": row["state"],
                                                  "merge_commit": row["merge_commit"]} for row in match]})
        report["focus"] = {**focus, "review_due": review_due, "repositories": repositories}
    return report


def refresh_queue(args):
    previous = json.loads(args.output.read_text()) if args.output.exists() else {}
    holds = hold_keys(json.loads(args.holds.read_text()))
    holds.update(url.casefold() for url in args.hold_pr)
    managed = (args.output.parent / "campaign.json").exists()
    priorities = {}
    if not managed:
        with args.priorities.open() as file:
            priorities = {row["repository"].casefold(): row for row in csv.DictReader(file, delimiter="\t")}
    roster = list(dict.fromkeys(args.roster.read_text().split()))
    if not roster or any(not PR_URL.fullmatch(url) for url in roster):
        raise ValueError("Expected a nonempty roster of GitHub PR URLs")
    focus = json.loads(args.focus.read_text()) if args.focus else None
    report = build_queue(json.loads(args.board.read_text()), roster,
                         priorities, json.loads(args.learning.read_text()), holds, previous,
                         {} if managed else repository_reputation(roster), focus, managed=managed)
    if report["changes"]:
        history = args.output.parent / "queue-history"
        history.mkdir(parents=True, exist_ok=True)
        (history / (report["observed_at"].replace(":", "") + ".json")).write_text(
            json.dumps(report, indent=2) + "\n")
    with NamedTemporaryFile(mode="w", dir=args.output.parent, delete=False) as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    Path(file.name).replace(args.output)
    return report
