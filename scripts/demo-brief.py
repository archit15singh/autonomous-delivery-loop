"""Replay a scripted local choice across separate ADL processes."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def demo(state):
    def run(*args):
        return json.loads(subprocess.check_output(
            [sys.executable, "-m", "delivery.upstream_next", state, *args],
            cwd=Path(__file__).resolve().parents[1], text=True,
        ))

    now = datetime.now(timezone.utc)
    stamp = now.isoformat()
    repo = "example/greetings"
    pr = f"https://github.com/{repo}/pull/42"
    proposal = "proposal:greeting"
    files = {
        "focus": dict(started_at=stamp, review_at=(now + timedelta(days=1)).isoformat(),
                      repositories=[{"repository": repo}]),
        "queue": dict(observed_at=stamp, pull_requests=[
            dict(url=pr, repository=repo, tier="active", state="OPEN", head="abc123", base="def456",
                 title="Update documentation", ci_action="investigate_failure")]),
        "queue-scan-health": dict(at=stamp, phase="complete", board="fresh", exit=0),
        "proposals": {proposal: dict(id=proposal, repository=repo, state="candidate",
                                     history=[dict(at=stamp, evidence="Empty names produce a blank greeting.")])},
        "engagement-holds": [], "next-step-deferrals": {}, "next-steps": {},
    }
    for name, data in files.items():
        (state / f"{name}.json").write_text(json.dumps(data))
    (state / "authorization.md").write_text("Local investigation only.")
    snapshot = state / "brief.json"
    brief = run("brief")
    snapshot.write_text(json.dumps(brief))
    print("Queue suggests", brief["items"][brief["legacy_choice"]]["context"])
    run("note", proposal, "--snapshot", snapshot,
        "--reason", "Investigate the user-visible greeting bug first.",
        "--wake", "Resume with the failing input.")
    resumed = run("brief")
    print("Recovered choice", resumed["last"]["choice"])
    print("Reason", resumed["last"]["reason"])

    # A new commit arrives while the greeting investigation is pending.
    files["queue"]["pull_requests"][0]["head"] = "abc124"
    (state / "queue.json").write_text(json.dumps(files["queue"]))
    changed = run("brief")
    print("Changed since checkpoint", ", ".join(changed["changed"]))

    def finish(brief, result, *learning):
        snapshot.write_text(json.dumps(brief))
        run("note", proposal, "--snapshot", snapshot, "--reason", "Check greeting edge cases.",
            "--wake", "Next input case", "--cleanup", "No build artifacts in this simulation",
            "--result", result, *learning)
        return run("brief")

    trial = finish(changed, "An empty string bypassed the default greeting.",
                   "--try-next", "Test whitespace alongside empty strings.")
    print("Try next", trial["experiment"]["change"])
    reviewed = finish(trial, "The whitespace case exposed a second blank greeting.",
                      "--verdict", "helped")
    print("Kept because", reviewed["lessons"][0]["evidence"])


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        demo(Path(directory))
