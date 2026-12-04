"""Interpret the autonomous loop's persisted action attempts."""

from .github import PR_URL


RECEIPT_FILE = "autonomous-loop-receipts.json"
WRITE_STAGES = frozenset({"publish", "outreach", "merge"})
EVIDENCE_FIELDS = ("id", "head", "base", "evidence", "signal")


def evidence_key(action):
    return tuple(action.get(field) for field in EVIDENCE_FIELDS)


class ReceiptHistory:
    """Index exact-evidence outcomes and subject-wide unresolved writes."""

    def __init__(self, receipts):
        self._attempted = receipts.keys()
        self._outcomes = {}
        self._unresolved_writes = set()
        for receipt in receipts.values():
            decision = receipt["decision"]
            action = decision["action"]
            outcomes = self._outcomes.setdefault(evidence_key(decision), {})
            outcomes[action] = receipt.get("result") or {"outcome": "uncertain"}
            if action in WRITE_STAGES and "result" not in receipt:
                self._unresolved_writes.add(decision["id"])

    def outcomes_for(self, item):
        return self._outcomes.get(evidence_key(item), {})

    def requires_reconciliation(self, decision):
        return (decision["action"] in WRITE_STAGES
                and decision["id"] in self._unresolved_writes)

    def attempted(self, decision):
        return decision["key"] in self._attempted


def published_urls(receipts):
    for receipt in receipts.values():
        result = receipt.get("result", {})
        if result.get("outcome") == "published" and PR_URL.fullmatch(result.get("url", "")):
            yield result["url"]
