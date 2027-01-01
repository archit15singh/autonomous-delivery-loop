"""Owner-only bounded queue for the existing single-consumer lane."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .pace import read


def preflight(repo, published, candidate):
    if not all(re.fullmatch("[a-f0-9]{40}", x) for x in (published, candidate)):
        raise ValueError("Need full published and candidate hashes")
    top = subprocess.check_output(
        ["git", "-C", repo, "rev-parse", "--show-toplevel"], text=True
    ).strip()
    if Path(top).resolve() != Path(repo).resolve():
        raise ValueError("Expected a checkout root")
    files = subprocess.check_output(
        [
            "git",
            "-C",
            repo,
            "diff",
            "--no-renames",
            "--name-only",
            "-z",
            published,
            candidate,
            "--",
            ".github/workflows/",
        ]
    )
    if files:
        raise ValueError(
            "Workflow change: hold for verified workflow permission before costly tests"
        )
    return "No workflow change. Independently confirm fork access, policies and current head."


def prepare(jobs, batch, reserve=False):
    suffix = ".reserve" if reserve else ".ready"
    if not 1 <= len(batch) <= 3:
        raise ValueError("Use one to three approved packets")
    existing = list(jobs.iterdir())
    if any(p.suffix == ".failed" for p in existing):
        raise ValueError("Reconcile failed jobs first")
    if sum(p.suffix == suffix for p in existing) + len(batch) > 3:
        raise ValueError("Queue full")
    names = {p.stem for p in existing}
    packets = {
        read(p)["packet"]
        for p in existing
        if p.suffix
        in {
            ".reserve",
            ".done",
            ".running",
            ".ready",
            ".held",
            ".no-change",
            ".fetch-error",
        }
    }
    output = []
    for row in batch:
        name, args, packet = row["name"], row["args"], row["packet"]
        if (
            not re.fullmatch("[a-z0-9_-]{1,96}", name)
            or name in names
            or packet in packets
        ):
            raise ValueError("Invalid or duplicate job")
        if (
            not isinstance(packet, str)
            or not packet.strip()
            or not isinstance(args, list)
            or not args
        ):
            raise ValueError("Invalid packet")
        if reserve and args != ["investigate"]:
            raise ValueError("Reserve only independent read-only investigations")
        if args != ["investigate"]:
            if args[0] != "worker" or not all(
                k in args
                for k in (
                    "--primary",
                    "--item",
                    "--base",
                    "--repo",
                    "--allow",
                    "--output",
                )
            ):
                raise ValueError("Invalid worker flags")
            if not all(
                Path(args[args.index(k) + 1]).is_absolute()
                for k in ("--repo", "--output")
            ):
                raise ValueError("Absolute checkout and output required")
        names.add(name)
        packets.add(packet)
        output.append((jobs / (name + suffix), {"args": args, "packet": packet}))
    return output


def submit(jobs, batch, claim=None, *, reserve=False):
    for dest, data in prepare(jobs, batch, reserve):
        data["claim"] = claim
        with tempfile.NamedTemporaryFile(dir=jobs, delete=False) as f:
            f.write(json.dumps(data).encode())
        try:
            os.link(f.name, dest)
        finally:
            os.unlink(f.name)


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"]:
        print(preflight(*sys.argv[2:]))
    elif sys.argv[1:] in (["submit"], ["reserve"]):
        from delivery.campaign import active, owner_guard

        STATE = active()
        ROOT = STATE / "pace"
        batch = json.load(sys.stdin)
        with owner_guard(STATE) as control:
            if control["owner"] != read(ROOT / "run.json")["owner"]:
                raise ValueError("Owner changed")
            submit(
                ROOT / "jobs",
                batch,
                control["claimed_at"],
                reserve=sys.argv[1] == "reserve",
            )
    else:
        sys.exit(
            "check CHECKOUT PUBLISHED_SHA CANDIDATE_SHA | submit|reserve < batch.json"
        )
