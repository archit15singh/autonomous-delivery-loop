"""Recorded project restrictions can narrow, never authorize, campaign actions."""
from datetime import datetime


SUBMISSION = ("code", "pr_description", "certification", "disclosure")


def entry(coverage, repo):
    if repo in coverage:
        return coverage[repo]
    return next((row for name, row in coverage.items() if name.casefold() == repo.casefold()), {})


def restriction(row, *actions):
    if row.get("publication_gate"):
        return row["publication_gate"]
    if "contribution_policy" not in row:
        return None
    note = row["contribution_policy"]
    if not isinstance(note, dict):
        return "Recheck incomplete contribution policy"
    rules = note.get("requirements")
    try:
        datetime.fromisoformat(note.get("checked_at"))
    except (TypeError, ValueError):
        return "Recheck contribution policy date"
    if (not str(note.get("source", "")).startswith("https://") or not isinstance(rules, dict)
            or not rules or rules.keys() - {*SUBMISSION, "comments"}):
        return "Recheck incomplete contribution policy"
    for action in actions:
        if action in rules and rules[action] not in ("allowed", "no_rule"):
            return f"Check {action} requirement ({rules[action]}) at {note['source']}"
    return None
