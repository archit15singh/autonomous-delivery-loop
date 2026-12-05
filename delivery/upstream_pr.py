"""Prepare a PR body from a successful exact-head local replay."""
from html import escape
import json
import os
from urllib.parse import urlsplit

from .revisions import git
from . import browser_proof
from .upstream import replay


def markdown_text(text):
    return escape(" ".join(text.split()), quote=False).replace("|", r"\|").replace("@", "&#64;")


def prepare(repo, contract, template, evidence_url, output, *, browser=None, realm_template=None, expected_candidate=None):
    parsed = urlsplit(evidence_url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
        or any(c.isspace() or c in "<>" for c in evidence_url)):
        raise ValueError("provide a public HTTPS location for the replay evidence")
    body = template.read_text().strip()
    if not body:
        raise ValueError("complete the upstream PR template before running the gate")
    if os.getenv("GITHUB_ACTIONS") == "true":
        raise ValueError("run upstream-prepare in the local development environment")

    # Refuse to prepare a body for a different checkout or a changed head.
    plan = json.loads(contract.read_bytes())
    candidate = plan["candidate"]
    if plan.get("readiness", {}).get("browser_required") is True and browser is None:
        raise ValueError("this UI change requires an exact-head browser receipt")
    proof = None
    if browser is not None:
        proof = browser_proof.capture(browser, head=candidate, base=plan["base"])
        if not proof.passed:
            raise ValueError("the browser primary and control checks must pass")
    head = expected_candidate or git("rev-parse", "HEAD", cwd=repo).decode().strip()
    if head != candidate:
        raise ValueError("the local checkout must be at the proposed PR head")
    receipt = replay(repo, contract, output, require_readiness=True, realm_template=realm_template)
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    if receipt["verdict"] != "verified":
        return receipt
    if (receipt["candidate"] != head or
            (expected_candidate is None and git("rev-parse", "HEAD", cwd=repo).decode().strip() != head)):
        raise ValueError("the proposed PR head changed during verification")

    if proof is not None:
        proof.archive(output / "browser-evidence")
    readiness = receipt["readiness"]
    lines = [
        "### Local verification", "",
        f"Base `{receipt['base']}` · Candidate `{head}` · {readiness['platform']}",
        "",
        "| Check | Base | Candidate |",
        "| --- | --- | --- |",
        f"| {markdown_text(readiness['live_entrypoint'])} | {markdown_text(receipt['before']['signal'])} | "
        f"{markdown_text(receipt['after']['signal'])} |",
        f"| {markdown_text(readiness['setup']['candidate']['name'])} | Passed | Passed |",
    ]
    for control in readiness["controls"]["candidate"]:
        lines.append(f"| {markdown_text(control['name'])} | Passed | Passed |")
    lines.append(f"| {markdown_text(readiness['suite']['name'])} | — | Passed |")
    if proof is not None:
        lines.append("| Browser interaction and adjacent control | Observed | Verified |")
    if readiness["exclusions"]:
        lines.extend(["", "Coverage limits"])
        for kind, reason in readiness["exclusions"].items():
            lines.append(f"- {kind.capitalize()} scenarios omitted — {markdown_text(reason)}")
    if receipt.get("realm"):
        lines.extend(["", "Baseline and candidate ran in separate disposable Lima VMs. "
                      "Both guests were removed after verification."])
    lines.extend(["", f"[Replay receipt, commands, and logs](<{evidence_url}>)", ""])
    evidence = "\n".join(lines)
    (output / "verification.md").write_text(evidence)
    (output / "pr.md").write_text(body + "\n\n" + evidence)
    return receipt
