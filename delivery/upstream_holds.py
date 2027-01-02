"""Interpret engagement holds for the upstream campaign."""


STANDING_PR_HOLD = "https://github.com/nektos/act/pull/6265"


def hold_keys(entries):
    """Return case-insensitive keys for the standing PR hold and explicit repository or organization holds."""
    return {STANDING_PR_HOLD.casefold()} | {
        (entry.get("repository") or entry["organization"]).casefold()
        for entry in entries if entry["state"] == "do_not_engage"
    }
