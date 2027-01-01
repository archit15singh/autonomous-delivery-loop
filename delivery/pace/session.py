"""Register an existing campaign claim and run one lane with local reporting."""

import argparse
import os
import subprocess
import sys

from delivery.campaign import active, owner_guard
from delivery.run_state import record

from . import lane
from .pace import read


def register(state, owner):
    root = state / "pace"
    with owner_guard(state) as control:
        if control["owner"] != owner:
            raise ValueError("Expected the current owner thread")
        root.mkdir(mode=0o700, exist_ok=True)
        jobs = root / "jobs"
        jobs.mkdir(mode=0o700, exist_ok=True)
        for packet in jobs.iterdir():
            if packet.suffix in {".running", ".failed"} or (
                packet.suffix in {".ready", ".reserve"}
                and read(packet).get("claim") != control["claimed_at"]
            ):
                raise ValueError(f"Reconcile {packet.name} before starting")
        path = root / "run.json"
        cfg = read(path) if path.exists() else {"start": control["claimed_at"]}
        cfg["owners"] = sorted(
            set(cfg.get("owners", [])) | {cfg.get("owner", owner), owner}
        )
        cfg["owner"] = owner
        (root / "verified-repairs.jsonl").touch(mode=0o600, exist_ok=True)
        record(path, cfg)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--register-only", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    state = active()
    register(state, args.owner)
    if args.register_only:
        return
    reporter = subprocess.Popen(
        [sys.executable, "-B", "-u", "-m", "delivery.pace.local_report"],
        env={k: v for k, v in os.environ.items() if k != "ADL_RUN_ID"},
    )
    try:
        lane.run()
    finally:
        if reporter.poll() is None:
            reporter.terminate()
        reporter.wait()


if __name__ == "__main__":
    main()
