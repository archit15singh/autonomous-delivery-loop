"""Bind campaign VM runs and their publication files to the planned revisions."""

from hashlib import sha256
import json
from pathlib import Path

from .run_state import record
from .test_realm import DEFAULT_TEMPLATE, ERRORS
from .upstream import reproduce
from .upstream_pr import prepare


def run(state, action):
    stage = action["action"]
    job = action["recipe"][stage]
    repo, contract = (Path(job[key]) for key in ("repo", "contract"))
    template = Path(job.get("template", DEFAULT_TEMPLATE))
    output = (state / "realm-runs" / action["key"]).resolve()
    raw = contract.read_bytes()
    plan = json.loads(raw)

    if stage == "verify":
        revision = action["head"] or job.get("revision")
        if plan["revision"] != revision or not 0 < plan["expected"]["exit"] < 255:
            raise ValueError("realm reproduction must expect failure on the planned revision")
    elif stage == "verify_candidate":
        base = action["base"] or job.get("base")
        if not base or plan["base"] != base or plan["candidate"] != action["candidate"]:
            raise ValueError("realm replay must match the planned base and candidate")
    else:
        raise ValueError("test realm supports reproduction and candidate verification")

    # Use the same contract bytes for revision validation and execution.
    output.parent.mkdir(parents=True, exist_ok=True)
    snapshot = output.with_suffix(".contract.json")
    with snapshot.open("xb") as file:
        file.write(raw)
    common = {"head": action["head"], "backend": "lima"}
    try:
        if stage == "verify":
            receipt = reproduce(repo, snapshot, output, template)
            record(output / "receipt.json", receipt)
            return {**common, "outcome": "reproduced" if receipt["verdict"] == "matched" else "blocked",
                    "evidence": str(output / "receipt.json")}
        receipt = prepare(repo, snapshot, Path(job["body_template"]), job["evidence_url"],
                          output, realm_template=template,
                          browser=Path(job["browser_proof"]) if job.get("browser_proof") else None)
    except ERRORS as exc:
        return {**common, "outcome": "blocked", "evidence": str(output),
                "reason": f"Test realm did not complete ({type(exc).__name__})."}
    result = {**common, "candidate": action["candidate"],
              "base": base, "evidence": str(output / "receipt.json")}
    if receipt["verdict"] != "verified":
        return {**result, "outcome": "blocked"}
    files = {}
    for key, name in (("body", "pr.md"), ("summary", "verification.md")):
        path = output / name
        files[key] = {"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest()}
    return {**result, "outcome": "verified", "realm_files": files}


def verified_file(file):
    path = Path(file["path"])
    content = path.read_bytes()
    if sha256(content).hexdigest() != file["sha256"]:
        raise ValueError("test realm evidence changed after verification")
    return content.decode()
