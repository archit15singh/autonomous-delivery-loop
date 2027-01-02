"""Interpret the autonomous loop's persisted action attempts."""

from .github import PR_URL


RECEIPT_FILE = "autonomous-loop-receipts.json"
WRITE_STAGES = frozenset({"publish", "outreach", "merge"})
EVIDENCE_FIELDS = ("id", "head", "base", "evidence", "signal")


def unfinished_attempt(receipt):
    result = receipt.get("result")
    return not result or result.get("outcome") in {"interrupted", "uncertain"}


def evidence_key(action):
    return tuple(action.get(field) for field in EVIDENCE_FIELDS)


class ReceiptHistory:
    """Index exact-evidence outcomes and subject-wide unresolved writes."""

    def __init__(self, receipts):
        self._attempted = receipts.keys()
        self._outcomes = {}
        self._unresolved_writes = set()
        self._interrupted = {}
        for receipt in receipts.values():
            decision = receipt["decision"]
            action = decision["action"]
            outcomes = self._outcomes.setdefault(evidence_key(decision), {})
            result = receipt.get("result")
            if action in WRITE_STAGES and unfinished_attempt(receipt):
                self._unresolved_writes.add(decision["id"])
            elif not result or result.get("outcome") == "interrupted":
                self._interrupted[(evidence_key(decision), action)] = (result or {}).get("reason")
                continue
            outcomes[action] = result or {"outcome": "uncertain"}

    def outcomes_for(self, item):
        return self._outcomes.get(evidence_key(item), {})

    def requires_reconciliation(self, decision):
        return (decision["action"] in WRITE_STAGES
                and decision["id"] in self._unresolved_writes)

    def interruption(self, decision):
        key = (evidence_key(decision), decision["action"])
        if key in self._interrupted:
            return self._interrupted[key] or "The job ended without recording a result."
        return None

    def attempted(self, decision):
        return decision["key"] in self._attempted


def published_urls(receipts):
    for receipt in receipts.values():
        result = receipt.get("result", {})
        if result.get("outcome") == "published" and PR_URL.fullmatch(result.get("url", "")):
            yield result["url"]
