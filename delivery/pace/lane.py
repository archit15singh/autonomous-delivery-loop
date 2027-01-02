import json
import os
import subprocess
import sys
import time

from delivery.campaign import active, held, lock, owner_guard
from .pace import read


def log(*s):
    print(time.strftime("%H:%M:%S"), *s, flush=True)


def take(jobs, claim):
    """While holding owner_guard, refill from approved packets and take one."""
    if any(jobs.glob("*.running")) or any(jobs.glob("*.failed")):
        raise ValueError("Reconcile unfinished or failed work before dispatch")
    ready = sorted(jobs.glob("*.ready"))
    reserve = sorted(jobs.glob("*.reserve"))
    patches = []
    for packet in ready + reserve:
        data = json.loads(packet.read_text())
        if data.get("claim") != claim:
            raise ValueError("Reconcile stale packets before dispatch")
        if data["args"][0] == "worker":
            if packet.suffix == ".reserve":
                raise ValueError("Reserve must be read-only")
            patches.append(packet)
    if not ready and not reserve:
        return None
    # Give explicitly staged jobs precedence over reserve work.
    selected = (ready or reserve).pop(ready.index(patches[0]) if patches else 0)
    if patches:
        state = jobs.parent.parent
        receipt = state / "heavy.json"
        if held(state / ".heavy.lock") or (receipt.exists() and read(receipt).get("status") in {"running", "interrupted"}):
            return None
    running = selected.rename(selected.with_suffix(".running"))
    for packet in reserve[: max(0, 3 - len(ready))]:
        packet.rename(packet.with_suffix(".ready"))
    return running


def run():
    state = active()
    root = state / "pace"
    os.umask(0o077)
    cfg = json.loads((root / "run.json").read_text())
    control = json.loads((state / "campaign.json").read_text())
    if control.get("status") != "running":
        sys.exit("ADL paused or inactive")
    if control["owner"] != cfg["owner"]:
        sys.exit("Unexpected owner")
    with owner_guard(state):
        pass
    from .flow import screen
    scan = state / "queue-scan-health.json"
    screened = None
    with lock(root / "lane.lock", idle=True):
        log("ADL   /   Sol Medium worker   /   independent patches and investigations")
        while True:
            try:
                with owner_guard(state) as current:
                    q = take(root / "jobs", current["claimed_at"])
                    if q is None and scan.is_file() and (state / "intake-priorities.json").is_file():
                        stamp = scan.stat().st_mtime_ns
                        if stamp != screened:
                            screened = stamp
                            try:
                                if screen(state, current):
                                    q = take(root / "jobs", current["claimed_at"])
                            except (ValueError, KeyError, OSError, TypeError) as exc:
                                log("Screening unavailable", type(exc).__name__)
            except ValueError as exc:
                sys.exit(str(exc))
            if q is None:
                time.sleep(1)
                continue
            try:
                d = json.loads(q.read_text())
                if d.get("claim") != control["claimed_at"]:
                    raise ValueError("Stale job")
                args = d["args"]
                if not isinstance(args, list) or args[0] not in (
                    "worker",
                    "investigate",
                ):
                    raise ValueError("Invalid task")
                log("Running", args[0], ascii(q.stem))
                proc = subprocess.Popen(
                    [sys.executable, "-B", "-m", "delivery.adl_codex", *args],
                    env={**os.environ, "ADL_PACE_JOB": q.stem},
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                data = d["packet"]
                while True:
                    try:
                        out, _ = proc.communicate(data, timeout=30)
                        break
                    except subprocess.TimeoutExpired:
                        data = None
                        log("Working", ascii(q.stem))
                q.with_suffix(".out").write_text(out)
                print(
                    "".join(c for c in out[:2600] if c.isprintable() or c == "\n"),
                    flush=True,
                )
                q.rename(q.with_suffix(".failed" if proc.returncode else ".done"))
                log(
                    "Exit", proc.returncode, "·", ascii(q.stem), "· ready for next task"
                )
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                subprocess.SubprocessError,
            ) as e:
                log(type(e).__name__)
                q.rename(q.with_suffix(".failed"))


if __name__ == "__main__":
    run()
