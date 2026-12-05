"""Bind campaign VM runs, scoped repairs and publication files to planned revisions."""

from hashlib import sha256
import json
from pathlib import Path

from .patch_checkout import commit_patch
from .revisions import FULL_REVISION, check_scope
from .run_state import record
from .test_realm import DEFAULT_TEMPLATE, ERRORS, LimaRealm
from .upstream import reproduce, run_check, run_named, validate_command
from .upstream_pr import prepare


def repair(repo, contract, output, template):
    revision, allowed, command = (contract[key] for key in ("revision", "allowed_paths", "command"))
    timeout = contract.get("timeout_seconds", 180)
    signal = contract["contains"]
    validate_command(command)
    if (not FULL_REVISION.fullmatch(revision) or not isinstance(allowed, list) or not allowed
            or not all(isinstance(name, str) and name for name in allowed)
            or not isinstance(signal, str) or not signal.strip() or type(timeout) is not int or timeout < 1):
        raise ValueError("realm repair needs an exact revision, allowed paths, expected output and timeout")
    setup = contract.get("setup")
    if setup:
        validate_command(setup["command"])
    output.mkdir(parents=True, exist_ok=False)
    realm = LimaRealm(output, template)
    patch = None
    with realm.checkout(repo.resolve(), None, revision, "repair") as workspace:
        prepared = run_named(workspace, setup, timeout, output / "setup.log") if setup else None
        checked = (run_check(workspace.folder, command, timeout, {"exit": 0, "contains": signal},
                             output / "repair.log", prefix=workspace.prefix)
                   if not prepared or prepared["passed"] else None)
        if checked and checked["passed"]:
            if workspace.git("rev-parse", "HEAD").decode().strip() != revision:
                raise ValueError("realm repair changed the observed revision")
            workspace.git("add", "-A")
            changed = workspace.git("diff", "--cached", "--no-renames", "--name-only", "-z", revision)
            check_scope(changed.decode().split("\0")[:-1], allowed)
            patch = workspace.git("diff", "--cached", "--binary", "--no-ext-diff", revision)
    result = {"revision": revision, "setup": prepared, "check": checked, "realm": "realm.json",
              "realm_sha256": sha256(realm.path.read_bytes()).hexdigest()}
    if patch and realm.verified:
        (output / "candidate.patch").write_bytes(patch)
        candidate = commit_patch(repo, revision, patch, allowed, contract["message"])
        result.update(candidate=candidate, patch_sha256=sha256(patch).hexdigest())
    return result


def run(state, action):
    stage = action["action"]
    job = action["recipe"][stage]
    repo, contract = (Path(job[key]) for key in ("repo", "contract"))
    template = Path(job.get("template", DEFAULT_TEMPLATE))
    output = (state / "realm-runs" / action["key"]).resolve()
    raw = contract.read_bytes()
    plan = json.loads(raw)

    if stage in {"verify", "repair"}:
        revision = action["head"] or job.get("revision")
        if plan["revision"] != revision:
            raise ValueError("test realm job must match the planned revision")
        if stage == "verify" and not 0 < plan["expected"]["exit"] < 255:
            raise ValueError("realm reproduction must expect failure")
        if stage == "repair":
            proof = action.get("proof", {})
            if proof.get("backend") != "lima" or proof.get("outcome") != "reproduced" or proof.get("revision") != revision:
                raise ValueError("realm repair requires a reproduced failure on the same revision")
    elif stage == "verify_candidate":
        base = action["base"] or job.get("base")
        candidate = action["candidate"]
        if (not base or plan["base"] != base or not FULL_REVISION.fullmatch(candidate or "")
                or plan.get("candidate", candidate) != candidate):
            raise ValueError("realm replay must match the planned base and candidate")
        if "candidate" not in plan:
            raw = (json.dumps({**plan, "candidate": candidate}, indent=2) + "\n").encode()
    else:
        raise ValueError("unsupported test realm job")

    # Reuse the validated contract bytes throughout the run.
    output.parent.mkdir(parents=True, exist_ok=True)
    snapshot = output.with_suffix(".contract.json")
    with snapshot.open("xb") as file:
        file.write(raw)
    evidence = output / "receipt.json"
    common = {"head": action["head"], "backend": "lima", "evidence": str(evidence)}
    try:
        if stage == "verify":
            receipt = reproduce(repo, snapshot, output, template)
            record(evidence, receipt)
            return {**common, "outcome": "reproduced" if receipt["verdict"] == "matched" else "blocked",
                    "revision": revision}
        if stage == "repair":
            receipt = repair(repo, plan, output, template)
            record(evidence, {**receipt, "contract_sha256": sha256(raw).hexdigest()})
            if receipt.get("candidate"):
                return {**common, "outcome": "candidate", "candidate": receipt["candidate"], "revision": revision}
            return {**common, "outcome": "blocked"}
        receipt = prepare(repo, snapshot, Path(job["body_template"]), job["evidence_url"], output,
                          realm_template=template, expected_candidate=action["candidate"],
                          browser=Path(job["browser_proof"]) if job.get("browser_proof") else None)
    except ERRORS as exc:
        return {**common, "outcome": "blocked", "evidence": str(output),
                "reason": f"Test realm did not complete ({type(exc).__name__})."}
    result = {**common, "candidate": action["candidate"], "base": base}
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
