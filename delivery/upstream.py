"""Run the same regression against pinned upstream and candidate checkouts."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .process import logged_command
from .revisions import FULL_REVISION, check_candidate, git
from .test_realm import LimaRealm, environment


def validate_command(command):
    if not isinstance(command, list) or not command or any(not isinstance(arg, str) for arg in command):
        raise ValueError("command must be a nonempty argument list")


def run_check(folder, command, timeout, expected, log, *, prefix=()):
    with log.open("wb") as output:
        exit_code = logged_command([*prefix, *command], folder, output, timeout)
    data = log.read_bytes()
    signal = expected["contains"]
    matched = signal.encode() in data
    return {
        "exit": exit_code,
        "expected_exit": expected["exit"],
        "signal": signal,
        "signal_observed": matched,
        "log": log.name,
        "log_sha256": sha256(data).hexdigest(),
        "passed": exit_code == expected["exit"] and matched and (not prefix or exit_code != 255),
    }


def readiness_checks(profile):
    def named_check(item):
        if not isinstance(item.get("name"), str) or not item["name"].strip():
            raise ValueError("each readiness check needs a reviewer-facing name")
        validate_command(item["command"])
        if not isinstance(item.get("contains"), str) or not item["contains"].strip():
            raise ValueError("each readiness check needs an expected output signal")
        return item

    setup = named_check(profile["setup"])
    controls = profile["controls"]
    if not isinstance(controls, list):
        raise ValueError("controls must be a list")
    for control in controls:
        named_check(control)
    exclusions = profile["exclusions"]
    kinds = [control["kind"] for control in controls]
    optional = {"boundary", "failure"}
    if (not isinstance(exclusions, dict) or set(exclusions) - optional
        or any(not isinstance(reason, str) or not reason.strip() for reason in exclusions.values())
        or kinds.count("normal") < 1 or not optional.intersection(kinds)
        or set(kinds) & set(exclusions)
        or set(kinds) | set(exclusions) != {"normal", "boundary", "failure"}):
        raise ValueError("run a normal control and a boundary or failure control, and explain any omitted class")
    if not isinstance(profile["live_entrypoint"], str) or not profile["live_entrypoint"].strip():
        raise ValueError("describe the live entry point exercised by the replay")
    return setup, controls, named_check(profile["suite"])


def run_named(workspace, check, timeout, log):
    result = run_check(workspace.folder, check["command"], timeout,
                       {"exit": 0, "contains": check["contains"]}, log, prefix=workspace.prefix)
    return {**result, "name": check["name"], "command": check["command"]}


def replay(repo, contract_file, output, *, require_readiness=False, realm_template=None):
    raw_contract = contract_file.read_bytes()
    contract = json.loads(raw_contract)
    base, candidate = contract["base"], contract["candidate"]
    allowed = contract["allowed_paths"]
    regression = contract["regression_paths"]
    command = contract["command"]
    before, after = contract["before"], contract["after"]
    timeout = contract.get("timeout_seconds", 180)

    validate_command(command)
    if require_readiness and "readiness" not in contract:
        raise ValueError("submission needs a local readiness profile")
    profile = contract.get("readiness")
    checks = readiness_checks(profile) if "readiness" in contract else None
    if type(timeout) is not int or timeout < 1:
        raise ValueError("timeout_seconds must be positive")
    if (
        type(before["exit"]) is not int or before["exit"] < 1
        or type(after["exit"]) is not int or after["exit"] != 0
        or any(not isinstance(item["contains"], str) or not item["contains"] for item in (before, after))
    ):
        raise ValueError("supply a failing base exit, a successful candidate exit, and both output signals")

    repo = repo.resolve()
    changed = check_candidate(candidate, base, allowed, cwd=repo)
    if (not regression and not checks) or not set(regression).issubset(changed):
        raise ValueError("regression_paths must name changed files in the candidate")
    if set(regression) == set(changed):
        raise ValueError("the baseline must exclude at least one candidate file")

    # Apply only the regression fixture. All implementation files stay at the base.
    patch = None
    if regression:
        patch = git("--literal-pathspecs", "diff", "--binary", "--no-ext-diff",
                    base, candidate, "--", *regression, cwd=repo)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    runner = environment(output, realm_template)
    preserve_tree = bool(checks or realm_template)
    with TemporaryDirectory(prefix="adl-replay-") as temporary:
        root = Path(temporary)
        base_folder, candidate_folder = root / "base", root / "candidate"
        setup_results, controlled = {}, {"baseline": [], "candidate": []}
        suite_result = None
        reproduction = {}
        for label, folder, revision, expected, log in (
            ("baseline", base_folder, base, before, "before.log"),
            ("candidate", candidate_folder, candidate, after, "after.log"),
        ):
            with runner.checkout(repo, folder, revision, label) as workspace:
                if label == "baseline" and patch:
                    apply = ["apply", "--index"] if preserve_tree else ["apply"]
                    workspace.git(*apply, payload=patch)
                expected_tree = workspace.git("write-tree") if preserve_tree else None
                if checks:
                    setup, controls, suite = checks
                    result = run_named(workspace, setup, timeout, output / f"{label}-setup.log")
                    setup_results[label] = result
                    if not result["passed"]:
                        reproduction[label] = {"passed": False, "skipped": "setup failed"}
                        continue
                reproduction[label] = run_check(workspace.folder, command, timeout, expected,
                                                output / log, prefix=workspace.prefix)
                if checks:
                    controlled[label] = [
                        run_named(workspace, control, timeout, output / f"{label}-control-{index}.log")
                        for index, control in enumerate(controls, 1)
                    ]
                    if label == "candidate":
                        suite_result = run_named(workspace, suite, timeout, output / "suite.log")
                if preserve_tree:
                    # Logs and build caches may be untracked. Preserve the tested tracked sources.
                    if (workspace.git("rev-parse", "HEAD").decode().strip() != revision
                        or workspace.git("diff", "--name-only")
                        or workspace.git("write-tree") != expected_tree):
                        raise ValueError(f"{label} commands changed the tracked checkout")
    before_result, after_result = reproduction["baseline"], reproduction["candidate"]
    passed = before_result["passed"] and after_result["passed"]
    readiness = {}
    if checks:
        passed = (passed and all(item["passed"] for item in setup_results.values())
                  and all(item["passed"] for results in controlled.values() for item in results)
                  and bool(suite_result and suite_result["passed"]))
        readiness = {"readiness": {
            "platform": runner.platform,
            "live_entrypoint": profile["live_entrypoint"],
            "setup": setup_results,
            "controls": controlled,
            "suite": suite_result,
            "exclusions": profile["exclusions"],
        }}
    realm = {}
    if isinstance(runner, LimaRealm):
        passed = passed and runner.verified
        realm = {"realm": "realm.json", "realm_sha256": sha256(runner.path.read_bytes()).hexdigest()}
    return {
        "base": base,
        "candidate": candidate,
        "contract_sha256": sha256(raw_contract).hexdigest(),
        "regression_paths": regression,
        "command": command,
        "before": before_result,
        "after": after_result,
        **readiness,
        **realm,
        "verdict": "verified" if passed else "unverified",
    }


def reproduce(repo, contract_file, output, realm_template):
    """Run the reported behavior on the exact observed revision before editing."""
    raw = contract_file.read_bytes()
    contract = json.loads(raw)
    revision, command, expected = contract["revision"], contract["command"], contract["expected"]
    validate_command(command)
    timeout = contract.get("timeout_seconds", 180)
    if (not FULL_REVISION.fullmatch(revision) or type(timeout) is not int or timeout < 1
            or type(expected["exit"]) is not int or not 0 <= expected["exit"] < 255
            or not isinstance(expected["contains"], str) or not expected["contains"].strip()):
        raise ValueError("provide an exact revision, timeout, expected exit and output signal")
    setup = contract.get("setup")
    if setup is not None:
        validate_command(setup["command"])
        if not setup["name"].strip() or not setup["contains"].strip():
            raise ValueError("setup needs a name and an output signal")
    output.mkdir(parents=True, exist_ok=False)
    runner = LimaRealm(output, realm_template)
    with runner.checkout(repo.resolve(), None, revision, "reproduction") as workspace:
        prepared = run_named(workspace, setup, timeout, output / "setup.log") if setup else None
        check = (run_check(workspace.folder, command, timeout, expected, output / "reproduction.log",
                           prefix=workspace.prefix)
                 if not prepared or prepared["passed"] else None)
        if (workspace.git("rev-parse", "HEAD").decode().strip() != revision
                or workspace.git("diff", "--name-only", "HEAD")):
            raise ValueError("reproduction changed the tracked checkout")
    matched = bool(check and check["passed"] and runner.verified)
    return {"revision": revision, "contract_sha256": sha256(raw).hexdigest(),
            "command": command, "setup": prepared, "check": check, "realm": "realm.json",
            "realm_sha256": sha256(runner.path.read_bytes()).hexdigest(),
            "verdict": "matched" if matched else "unverified"}
