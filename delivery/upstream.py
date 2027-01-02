"""Run the same regression against pinned upstream and candidate checkouts."""
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .process import logged_command
from .revisions import FULL_REVISION, check_candidate, git
from .test_realm import LimaRealm, environment


INPUT_DIRECTORY = "replay-inputs"
INPUT_PREFIX = "{inputs}/"


def read_replay_inputs(folder, manifest):
    if not isinstance(manifest, dict):
        raise ValueError("replay_inputs must map file paths to SHA-256 digests")
    root = folder.resolve()
    files = {}
    for name, digest in manifest.items():
        path = Path(name)
        if (path.is_absolute() or path.as_posix() != name or ".." in path.parts
                or name == "." or path.parts[0] == "contract.json"):
            raise ValueError(f"invalid replay input path: {name}")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"invalid replay input digest: {name}")
        source = (root / path).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError(f"replay input must be a file within the contract directory: {name}")
        content = source.read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"replay input digest mismatch: {name}")
        files[name] = content
    return files


def check_replay_bundle(output, receipt):
    folder = output / INPUT_DIRECTORY
    contract = (folder / "contract.json").read_bytes()
    if (sha256(contract).hexdigest() != receipt["contract_sha256"]
            or json.loads(contract)["replay_inputs"] != receipt["replay_inputs"]):
        raise ValueError("archived replay contract does not match the receipt")
    read_replay_inputs(folder, receipt["replay_inputs"])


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


def validate_expectations(timeout, before, after):
    if type(timeout) is not int or timeout < 1:
        raise ValueError("timeout_seconds must be positive")
    if (
        type(before["exit"]) is not int or before["exit"] < 1
        or type(after["exit"]) is not int or after["exit"] != 0
        or any(not isinstance(item["contains"], str) or not item["contains"] for item in (before, after))
    ):
        raise ValueError("supply a failing base exit, a successful candidate exit, and both output signals")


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
    manifest = contract.get("replay_inputs", {})
    files = read_replay_inputs(contract_file.parent, manifest)
    fixture = contract.get("regression_patch")
    if "regression_patch" in contract and (
        not isinstance(fixture, str) or fixture not in files or not files[fixture] or regression
    ):
        raise ValueError("regression_patch must name a pinned input and replace regression_paths")
    output = output.resolve()
    if realm_template and files:
        raise ValueError("pinned host replay inputs require local replay, not a Lima realm")
    input_folder = output / INPUT_DIRECTORY

    def bind(arguments):
        bound = []
        for arg in arguments:
            if arg.startswith(INPUT_PREFIX):
                name = arg.removeprefix(INPUT_PREFIX)
                if name not in files:
                    raise ValueError(f"undeclared replay input: {name}")
                arg = str(input_folder / name)
            bound.append(arg)
        return bound

    bound_command = bind(command)
    if checks:
        setup, controls, suite = checks
        checks = ({**setup, "command": bind(setup["command"])},
                  [{**control, "command": bind(control["command"])} for control in controls],
                  {**suite, "command": bind(suite["command"])})
    validate_expectations(timeout, before, after)

    repo = repo.resolve()
    changed = check_candidate(candidate, base, allowed, cwd=repo)
    if (not regression and not checks and not fixture) or not set(regression).issubset(changed):
        raise ValueError("regression_paths must name changed files in the candidate")
    if set(regression) == set(changed):
        raise ValueError("the baseline must exclude at least one candidate file")

    # Whole-file fixtures remain supported. A reviewed patch can select test hunks.
    patch = None
    if fixture:
        patch = files[fixture]
        candidate_tree = git("rev-parse", f"{candidate}^{{tree}}", cwd=repo)
    elif regression:
        patch = git("--literal-pathspecs", "diff", "--binary", "--no-ext-diff",
                    base, candidate, "--", *regression, cwd=repo)
    output.mkdir(parents=True, exist_ok=False)
    runner = environment(output, realm_template)
    preserve_tree = bool(checks or realm_template or fixture)
    if files:
        input_folder.mkdir()
        (input_folder / "contract.json").write_bytes(raw_contract)
        for name, content in files.items():
            target = input_folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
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
                    if fixture:
                        patched = workspace.git("diff", "--cached", "--no-renames", "--name-only", "-z")
                        paths = patched.decode().split("\0")[:-1]
                        if not paths or not set(paths).issubset(changed):
                            raise ValueError("regression patch must touch only files changed by the candidate")
                        if workspace.git("write-tree") == candidate_tree:
                            raise ValueError("regression patch applies the entire candidate to the baseline")
                if label == "candidate" and fixture:
                    workspace.git("apply", "--reverse", "--check", payload=patch)
                expected_tree = workspace.git("write-tree") if preserve_tree else None
                if checks:
                    setup, controls, suite = checks
                    result = run_named(workspace, setup, timeout, output / f"{label}-setup.log")
                    setup_results[label] = result
                    if not result["passed"]:
                        reproduction[label] = {"passed": False, "skipped": "setup failed"}
                        continue
                reproduction[label] = run_check(workspace.folder, bound_command, timeout, expected,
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
    receipt = {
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
    if files:
        receipt["replay_inputs"] = manifest
        check_replay_bundle(output, receipt)
    if fixture:
        receipt["regression_patch"] = fixture
    return receipt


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
