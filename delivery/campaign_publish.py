"""Preview or apply one verified fork update for a managed campaign."""

import argparse
from datetime import datetime, timezone
import json
import re
from pathlib import Path

from .campaign import lock, owner_guard
from .github import LOOKUP_ERRORS, PR_URL, gh_json
from .revisions import FULL_REVISION
from .upstream_actions import digest
from .upstream_brief import build, load
from .upstream_loop import inspect, plan, publish_branch
from .upstream_next import project, read, write
from .upstream_receipts import RECEIPT_FILE, unfinished_attempt


def preview(state):
    data = load(state)
    now = datetime.now(timezone.utc)
    brief = build(data, now)
    intent = brief["last"] or {}
    subject = intent.get("choice", "")
    item = brief["items"].get(subject, {})
    match = PR_URL.fullmatch(subject)
    if (not match or intent.get("result") or not FULL_REVISION.fullmatch(intent.get("head") or "")
            or intent["head"] != item.get("head") or intent["version"] != brief["versions"].get(subject)
            or subject in brief["decisions"] or item.get("held") or item.get("feedback_status") or brief["warnings"] or brief["unfinished"]):
        raise ValueError("Need a pending PR intent with current, uninterrupted evidence")

    report = project({**data["queue"], "focus": data["focus"]}, data["proposals"], data["next-steps"],
                     now.isoformat(), brief["holds"], data["next-step-deferrals"], managed=True)
    policy = read(state / "autonomous-loop-policy.json", {})
    actions = plan(state, policy, report, data["receipts"])
    action = next((a for a in actions if a["id"] == subject and a["action"] == "publish"
                   and a["owner"] == "loop"), None)
    if (not action or match[1].casefold() != action["repository"].casefold()
            or action["repository"] not in brief["scope"]):
        raise ValueError("No authorized publication for this PR")
    job, proof = action["recipe"]["publish"], action.get("proof", {})
    author = data["focus"]["author"]
    fork = job.get("head_repository", "")
    if (job.get("adapter") != "github_branch" or job.get("post_realm_evidence")
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", fork)
            or fork.partition("/")[0].casefold() != author.casefold()
            or fork.casefold() == action["repository"].casefold()
            or not FULL_REVISION.fullmatch(action["base"] or "") or proof.get("base") != action["base"]
            or job["base"] != action["base"] or not FULL_REVISION.fullmatch(action.get("candidate", ""))
            or proof.get("head") != intent["head"] or action["candidate"] == intent["head"]
            or proof.get("candidate") != action["candidate"] or proof.get("outcome") != "verified"):
        raise ValueError("Expected a verified base, head and candidate for an authorized fork update")
    key = digest([action["key"], intent, brief["authorization"], brief["cutoff"], author])
    return key, action, author


def apply(state, key):
    with lock(state / ".autonomous-loop.lock", idle=True):
        with owner_guard(state):
            expected, action, author = preview(state)
            if expected != key:
                raise ValueError("Stale publication key")
        inspect(action)
        fork = action["recipe"]["publish"]["head_repository"]
        if (gh_json("api", "user")["login"].casefold() != author.casefold()
                or gh_json("pr", "view", action["id"], "--json", "author")["author"]["login"].casefold() != author.casefold()
                or not gh_json("api", f"repos/{fork}")["permissions"]["push"]):
            raise ValueError("Check GitHub account and fork push permission")

        path = state / RECEIPT_FILE
        history = read(path, {})
        receipt = {"decision": action}

        def reserve():
            with owner_guard(state):
                if preview(state)[0] != key:
                    raise ValueError("Campaign or publication changed during verification")
                receipt["at"] = datetime.now(timezone.utc).isoformat()
                history[action["key"]] = receipt
                write(path, history)

        # A lost response leaves the reservation unresolved for reconciliation.
        receipt["result"] = publish_branch(action, before_write=reserve)
        write(path, history)
        return receipt["result"]


def reconcile(state, url):
    """Confirm an uncertain fork push without retrying it."""
    with lock(state / ".autonomous-loop.lock", idle=True):
        path = state / RECEIPT_FILE
        history = read(path, {})
        with owner_guard(state, reconcile=True):
            pending = [r for r in history.values() if unfinished_attempt(r)
                       and r["decision"]["action"] == "publish" and r["decision"]["id"] == url]
            if len(pending) != 1 or not PR_URL.fullmatch(url):
                raise ValueError("Expected one unresolved publication for this PR")
            receipt = pending[0]
            action = receipt["decision"]
            job = action["recipe"]["publish"]
            if (not action.get("head") or job.get("adapter") != "github_branch"
                    or job.get("post_realm_evidence") or not FULL_REVISION.fullmatch(action["candidate"])):
                raise ValueError("Expected an existing fork update")
        remote = gh_json("pr", "view", url, "--json", "headRefOid")
        if remote["headRefOid"] != action["candidate"]:
            raise ValueError("Candidate not confirmed. Keep the receipt pending for review.")
        with owner_guard(state, reconcile=True):
            receipt["result"] = dict(outcome="published", candidate=action["candidate"], url=url, evidence=url)
            write(path, history)
        return receipt["result"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("key", nargs="?")
    parser.add_argument("--apply", action="store_true", help="Push the previewed candidate to its configured fork")
    parser.add_argument("--reconcile", metavar="PR_URL", help="Read GitHub and resolve a confirmed push locally")
    args = parser.parse_args()
    if bool(args.key) != args.apply or (args.reconcile and args.apply):
        parser.error("Supply a preview key and --apply together")
    try:
        if args.reconcile:
            output = reconcile(args.state, args.reconcile)
        elif args.apply:
            output = apply(args.state, args.key)
        else:
            with owner_guard(args.state):
                key, action, _ = preview(args.state)
                job = action["recipe"]["publish"]
                output = dict(key=key, pr=action["id"], head=action["head"], base=action["base"],
                              candidate=action["candidate"], fork=job["head_repository"], branch=job["branch"])
        print(json.dumps(output))
    except LOOKUP_ERRORS as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
