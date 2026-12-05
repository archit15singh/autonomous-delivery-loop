"""Interpret engagement holds for the upstream campaign."""


STANDING_PR_HOLD = "https://github.com/nektos/act/pull/6265"


def hold_keys(entries):
    """Return case-insensitive keys for explicitly held repositories or organizations."""
    return {
        (entry.get("repository") or entry["organization"]).casefold()
        for entry in entries if entry["state"] == "do_not_engage"
    }
