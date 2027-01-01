import json
import os
import subprocess
import sys
import time

from delivery.campaign import active, lock, owner_guard


def log(*s):
    print(time.strftime("%H:%M:%S"), *s, flush=True)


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
    with lock(root / "lane.lock", idle=True):
        log("ADL   /   Sol Medium worker   /   independent patches and investigations")
        while True:
            try:
                with owner_guard(state):
                    pass
            except ValueError:
                sys.exit("ADL stopped or authorization changed")
            if any((root / "jobs").glob("*.running")) or any(
                (root / "jobs").glob("*.failed")
            ):
                sys.exit("Reconcile unfinished or failed work before dispatch")
            jobs = sorted((root / "jobs").glob("*.ready"))
            if not jobs:
                time.sleep(2)
                continue
            p = jobs[0]
            q = p.with_suffix(".running")
            p.rename(q)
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
