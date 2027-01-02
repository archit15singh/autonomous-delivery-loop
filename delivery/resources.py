"""Run one bounded local build from the canonical campaign checkout."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import os
import signal
from shutil import disk_usage
import subprocess
import sys

from .campaign import active, lock, owner_guard
from .run_state import record
from .upstream_next import read

LIMITS = dict(GOMAXPROCS="2", CARGO_BUILD_JOBS="2", CMAKE_BUILD_PARALLEL_LEVEL="2", MAKEFLAGS="-j2")


def bounded(env):
    flags = [flag for flag in env.get("GOFLAGS", "").split() if not flag.startswith("-p=")]
    return {**env, **LIMITS, "GOFLAGS": " ".join([*flags, "-p=2"])}


def pressure():
    if sys.platform != "darwin":
        return None
    return int(subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], timeout=3))


def check(state, *, starting=False):
    with owner_guard(state):
        pass
    free = disk_usage(state).free // (1 << 30)
    level = pressure()
    if free < 15 or level not in (None, 1, 2) or (starting and level == 2):
        raise ValueError(f"Defer heavy work: {free} GiB free, memory pressure {level}")
    if starting and free < 25:
        print(f"Only {free} GiB free. Review eligible scratch before continuing.", file=sys.stderr)
    return dict(free_gib=free, pressure=level)


@contextmanager
def heavy(state, task):
    with lock(state / ".heavy.lock", idle=True):
        metrics = check(state, starting=True)
        path = state / "heavy.json"
        if read(path, {}).get("status") in {"running", "interrupted"}:
            raise ValueError("Reconcile interrupted work with delivery.resources --reviewed first")
        receipt = dict(task=task, started=datetime.now(timezone.utc).isoformat(), **metrics)
        record(path, dict(receipt, status="running"))
        try:
            yield receipt
        except BaseException as exc:
            record(path, dict(receipt, status="interrupted", error=type(exc).__name__))
            raise
        else:
            record(path, dict(receipt, status="failed" if receipt.get("exit_code") else "finished"))


def run(state, command, cwd):
    with heavy(state, "build") as receipt:
        env = bounded(os.environ)
        env.pop("ADL_RUN_ID", None)
        proc = subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True)
        try:
            while True:
                try:
                    receipt["exit_code"] = proc.wait(timeout=2)
                    return receipt["exit_code"]
                except subprocess.TimeoutExpired:
                    check(state)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=3)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            raise


def stop(signum, frame):
    raise SystemExit(128 + signum)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cwd")
    mode.add_argument("--reviewed", help="Record how interrupted local output was reconciled. Runs nothing.")
    parser.add_argument("command", nargs="*")
    args = parser.parse_args()
    try:
        state = active()
        if args.reviewed is not None:
            if args.command or not args.reviewed.strip():
                parser.error("Provide a review note without a command")
            with lock(state / ".heavy.lock", idle=True), owner_guard(state):
                path = state / "heavy.json"
                receipt = read(path, {})
                if receipt.get("status") not in {"running", "interrupted"}:
                    parser.error("No interrupted build")
                record(path, dict(receipt, status="reviewed", review=args.reviewed))
            return 0
        if not args.command:
            parser.error("Provide a build command after --")
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGHUP, stop)
        return run(state, args.command, args.cwd)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
