"""One optional, quota-only Kaggle experiment per bound campaign at a time."""
import argparse
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .campaign import active, owner_guard
from .upstream_next import read, write

TERMINAL = {"passed", "failed", "ERROR", "CANCEL_ACKNOWLEDGED"}


def allowance(api):
    account = api.get_config_value(api.CONFIG_NAME_USER)
    if not account or not re.fullmatch("[a-zA-Z0-9_-]+", account):
        raise ValueError("Authenticate with kaggle auth login")
    quota = api.quota_view().gpu_quota
    if not quota or quota.total_time_allowed is None or quota.time_used is None:
        raise ValueError("Unknown free GPU quota")
    return account, max(0, int((quota.total_time_allowed - quota.time_used).total_seconds()))


def submit(api, state, args):
    account, remaining = allowance(api)
    if not 60 <= args.seconds <= min(remaining, 1800):
        raise ValueError("Require 60–1800 seconds within free GPU quota")
    if not (re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo)
            and re.fullmatch("[0-9a-f]{40}", args.revision)
            and re.fullmatch(r"[\w./]+\.py", args.test)
            and not Path(args.test).is_absolute() and ".." not in Path(args.test).parts
            and args.select.strip() and args.expect > 0):
        raise ValueError("Require a public repo, full SHA, relative test file, selector and positive case count")
    root = state / "gpu"
    slug = "adl-" + secrets.token_hex(10)
    ref = account + "/" + slug
    with owner_guard(state):
        focus = read(state / "focus.json", {})
        cutoff = focus["review_at"]
        if args.repo not in {row["repository"] for row in focus["repositories"]}:
            raise ValueError("Outside approved roster")
        if (datetime.fromisoformat(cutoff) - datetime.now(timezone.utc)).total_seconds() <= args.seconds:
            raise ValueError("Insufficient campaign time")
        current = read(root / "current.json", None)
        if current is not None and current.get("status") not in TERMINAL:
            raise ValueError("Reconcile existing job before submitting")
        job = dict(ref=ref, repo=args.repo, revision=args.revision, test=args.test,
                   select=args.select, expect=args.expect, seconds=args.seconds, cutoff=cutoff)
        record = dict(job=job, status="submitting")
        folder = root / slug
        folder.mkdir(parents=True)
        write(root / "current.json", record)
    with TemporaryDirectory() as tmp:
        script = Path(__file__).with_name("gpu_worker.py").read_text()
        (Path(tmp) / "run.py").write_text(script + "\nexecute(" + repr(job) + ")\n")
        write(Path(tmp) / "kernel-metadata.json",
              dict(id=ref, title=slug, code_file="run.py", language="python", kernel_type="script",
                   is_private=True, enable_gpu=True, enable_internet=True))
        with owner_guard(state):
            pass
        response = api.kernels_push(tmp, timeout=str(args.seconds), acc="NvidiaTeslaT4")
    if response.error or response.ref != ref or not response.version_number:
        raise ValueError("Uncertain submission, inspect private kernel " + ref)
    record.update(version=response.version_number, status="submitted")
    write(folder / "submitted.json", record)
    with owner_guard(state):
        write(root / "current.json", record)
    return record


def verified(job, result):
    cases = result.get("cases", [])
    return bool(result.get("job") == job and result.get("head") == job["revision"]
            and type(result.get("exit")) is int and result["exit"] == 0 and result.get("cuda") and result.get("torch")
            and isinstance(result.get("devices"), list) and any(result["devices"])
            and isinstance(cases, list) and len(cases) == job["expect"]
            and result.get("incomplete") == [])


def poll(api, state, collect):
    root = state / "gpu"
    record = read(root / "current.json", None)
    if record is None or record["status"] in TERMINAL:
        return record
    job = record["job"]
    folder = root / job["ref"].split("/")[1]
    if "version" not in record:
        record = read(folder / "submitted.json", record)
    if "version" not in record:
        raise ValueError("Reconcile uncertain submission on Kaggle before retrying " + job["ref"])
    handle = job["ref"] + "/" + str(record["version"])
    status = api.kernels_status(handle).status.name
    if collect and status == "COMPLETE":
        with TemporaryDirectory(dir=folder) as tmp:
            api.kernels_output(handle, tmp, file_pattern=r"^adl\.(json|log)$", force=True)
            result = read(Path(tmp) / "adl.json", None)
            if not result or not (Path(tmp) / "adl.log").is_file():
                raise ValueError("Missing remote evidence")
            for name in ("adl.json", "adl.log"):
                (Path(tmp) / name).replace(folder / name)
        status = "passed" if verified(job, result) else "failed"
    with owner_guard(state):
        current = read(root / "current.json", {})
        if current.get("job") != job or current["status"] in TERMINAL:
            raise ValueError("Job changed during observation")
        record["status"] = status
        write(folder / "status.json", record)
        write(root / "current.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("available", "status", "collect"):
        commands.add_parser(name)
    push = commands.add_parser("submit")
    for name in ("repo", "revision", "test", "select"):
        push.add_argument("--" + name, required=True)
    push.add_argument("--expect", type=int, required=True)
    push.add_argument("--seconds", type=int, default=900)
    push.add_argument("--reviewed-public-ml", action="store_true", required=True)
    args = parser.parse_args()
    state = active()
    with owner_guard(state):
        pass
    from kaggle import api

    if args.command == "available":
        account, seconds = allowance(api)
        result = dict(account=account, free_gpu_seconds=seconds)
    elif args.command == "submit":
        result = submit(api, state, args)
    else:
        result = poll(api, state, args.command == "collect")
    print(json.dumps(result))
    if result and result.get("status") in TERMINAL - {"passed"}:
        raise SystemExit(1)
    if args.command == "collect" and (not result or result["status"] != "passed"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
