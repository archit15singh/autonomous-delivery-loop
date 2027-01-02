"""Choose and execute a bounded delivery action from the current campaign evidence."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
import re
from pathlib import Path
import subprocess
from urllib.parse import quote

from .contribution_policy import SUBMISSION, restriction
from . import upstream_realm_jobs
from .contributor_check import inspect_commits
from .github import PR_URL, gh_json
from .revisions import FULL_REVISION
from .upstream_actions import digest
from .upstream_ci import ci_failures, inspect_pr
from .upstream_holds import STANDING_PR_HOLD, hold_keys
from .upstream_next import pr_evidence, pr_signal, read, write
from .upstream_outreach import send
from .upstream_receipts import RECEIPT_FILE, WRITE_STAGES, ReceiptHistory
from .work_intake import issue_coverage

REPAIR_SIGNALS = {
    "investigate_failure", "resolve_conflicts", "check_branch_update",
    "inspect_review_feedback", "inspect_discussion", "inspect_missing_evidence",
}
RECIPE_OUTCOMES = {
    "qualify": {"qualified", "no_candidate", "blocked"},
    "verify": {"verified", "reproduced", "blocked"},
    "repair": {"candidate", "blocked"},
    "verify_candidate": {"verified", "blocked"},
    "publish": {"published", "blocked"},
}


def decision(item, action, *, owner="loop", reason, recipe=None, candidate=None, batch=None, proof=None):
    result = {"id": item["id"], "action": action, "owner": owner, "reason": reason,
              "head": item.get("head"), "base": item.get("base"), "signal": item.get("signal"),
              "evidence": item.get("evidence"), "repository": item.get("repository")}
    if "discussion_gate" in item:
        result["discussion_gate"] = item["discussion_gate"]
    if item.get("issue"):
        result["issue"] = item["issue"]
    if recipe:
        result["recipe"] = recipe
    if candidate:
        result["candidate"] = candidate
    if batch:
        result["batch"] = batch
    if proof:
        result["proof"] = proof
    result["key"] = digest(result)
    return result


def route(item, policy, done, batches):
    """Return the next stage and owner from the current evidence and its outcomes."""
    subject = item["id"]
    signal = item.get("signal")
    recipe = policy.get("jobs", {}).get(subject, {})
    options = {"recipe": recipe} if recipe else {}

    if item.get("state") in {"held", "merged", "closed", "abandoned", "backburner"}:
        return decision(item, "monitor", owner="monitor", reason=item["next"])
    if item["owner"] == "blocked" or (item["owner"] == "user" and item["kind"] == "pull_request"):
        return decision(item, "monitor", owner=item["owner"], reason=item["next"])
    if item["kind"] == "proposal" and item["owner"] == "monitor":
        return decision(item, "monitor", owner=item["owner"], reason=item["next"])

    if signal in {"await_maintainer_review", "await_approval"}:
        batch = batches.get(subject)
        if batch:
            return decision(item, "outreach", reason="Send the approved request after live deduplication.",
                            batch=batch)
        return decision(item, "monitor", owner="maintainer", reason=item["next"])
    if signal == "await_maintainer_merge":
        repo = (item.get("repository") or "").casefold()
        if repo in policy.get("merge_repositories", {}):
            return decision(item, "merge", reason="Merge a clean PR on its verified current head.")
        return decision(item, "monitor", owner="maintainer", reason=item["next"])

    ci_failed = signal == "investigate_failure"
    if ci_failed and "analyze_ci" not in done:
        return decision(item, "analyze_ci", reason="Collect failed check evidence for the exact head.")
    if ci_failed and done["analyze_ci"]["outcome"] == "external_gate":
        return decision(item, "monitor", owner="user", reason=done["analyze_ci"]["reason"])
    if item["kind"] == "proposal" and item.get("state") in {"published", "dropped"}:
        return decision(item, "monitor", owner="monitor", reason=item["next"])
    for outcome in done.values():
        if "issue_coverage" in outcome:
            owner = "operator" if outcome["issue_coverage"]["route"] == "wait" else "monitor"
            return decision(item, "monitor", owner=owner, reason=outcome["reason"])
    if item["kind"] != "proposal" and signal not in REPAIR_SIGNALS:
        return decision(item, "monitor", owner=item["owner"], reason=item["next"])
    if not recipe:
        return decision(item, "configure_job", owner="operator",
                        reason="Choose a trusted verification or implementation job for this subject.")

    observed = dict(done)
    for phase in ("verify", "repair", "verify_candidate"):
        if (recipe.get(phase, {}).get("adapter") == "test_realm"
                and observed.get(phase, {}).get("backend") != "lima"):
            observed.pop(phase, None)
    done = observed
    if item["kind"] == "proposal" and "qualify" not in done:
        stage = "qualify"
    elif item["kind"] == "proposal" and done["qualify"]["outcome"] != "qualified":
        stage = "monitor"
    elif (item["kind"] == "pull_request" or "verify" in recipe) and "verify" not in done:
        stage = "verify"
    elif "verify" in done and done["verify"]["outcome"] != "reproduced":
        stage = "monitor"
    elif "repair" not in done:
        stage = "repair"
    elif done["repair"]["outcome"] != "candidate":
        stage = "monitor"
    elif "verify_candidate" not in done:
        stage = "verify_candidate"
    elif done["verify_candidate"]["outcome"] == "verified" and "publish" not in done:
        stage = "publish"
    else:
        stage = "monitor"

    candidate = done.get("repair", {}).get("candidate")
    if stage == "monitor":
        return decision(item, stage, owner="monitor", reason="The current evidence has a recorded outcome.")
    if stage not in recipe:
        return decision(item, "configure_job", owner="operator", reason=f"No trusted {stage} job is configured.")
    proof = done.get({"repair": "verify", "publish": "verify_candidate"}.get(stage), {})
    return decision(item, stage, reason=f"Run the configured {stage} job.",
                    candidate=candidate, proof=proof, **options)


def contribution_gate(coverage, action):
    kind = action["action"]
    if kind not in {"repair", "publish", "outreach"}:
        return None
    if kind == "repair":
        actions = ("code",)
    elif kind == "outreach":
        actions = ("comments", "disclosure")
    elif action.get("head") and action["recipe"]["publish"].get("adapter") == "github_branch":
        actions = ("code", "certification", "disclosure")
        if posts_realm_evidence(action):
            actions += ("comments",)
    else:
        actions = SUBMISSION
    return restriction(coverage.get(action["repository"].casefold(), {}), *actions)


def project_rules(state):
    return {name.casefold(): row for name, row in read(state / "coverage.json", {}).items()}


def plan(state, policy, report, history):
    coverage = project_rules(state)
    holds = hold_keys(read(state / "engagement-holds.json", []))
    holds.add(STANDING_PR_HOLD)
    batches = {batch["pull_requests"][0]: batch for batch in policy.get("approved_outreach", [])}
    receipts = ReceiptHistory(history)
    results = []
    for item in report["items"]:
        if item["kind"] == "proposal":
            item = {**item, "evidence": digest([item["state"], item.get("history", [])])}
        repo = item["repository"].casefold()
        if {repo, repo.split("/")[0], item["id"].casefold()} & holds:
            result = decision(item, "monitor", owner="monitor", reason="Standing engagement hold.")
        else:
            result = route(item, policy, receipts.outcomes_for(item), batches)
        if receipts.requires_reconciliation(result):
            result.update(owner="operator", reason="Reconcile the previous write attempt with GitHub.")
        elif result["owner"] == "loop" and (interruption := receipts.interruption(result)):
            result.update(owner="operator", reason=f"{interruption} Review the attempt before retrying.")
        elif result["owner"] == "loop" and receipts.attempted(result):
            result.update(owner="monitor", reason="This exact decision already has an execution attempt.")
        if result["action"] in WRITE_STAGES and result["owner"] == "loop":
            needed = {result["action"]}
            if posts_realm_evidence(result):
                needed.add("post_realm_evidence")
            if not needed.issubset(policy.get("authorized_writes", [])):
                result.update(owner="operator", reason="This remote operation needs policy authorization.")
        if result["owner"] == "loop" and (gate := contribution_gate(coverage, result)):
            result.update(owner="operator", reason=gate)
        results.append(result)
    rank = {"merge": 0, "publish": 1, "analyze_ci": 2, "verify_candidate": 3,
            "outreach": 4, "verify": 5, "repair": 6, "qualify": 7}
    return sorted(results, key=lambda row: (row["owner"] != "loop", rank.get(row["action"], 99)))


def inspect(action):
    subject = action["id"]
    repo, number = PR_URL.fullmatch(subject).groups()
    live = inspect_pr(subject, repo, number, review=True)
    if live["state"] != "OPEN" or live["draft"] or live["head"] != action["head"]:
        raise ValueError("The live pull request changed. Refresh the queue.")
    review = live.get("review", {})
    normalized = {**live, "ci_action": live["action"], "checks": live["signals"],
                  "base": review.get("base_tip")}
    if action.get("base") and action["base"] != review.get("base_tip"):
        raise ValueError("The upstream base changed after planning. Refresh the queue.")
    if pr_signal(normalized) != action.get("discussion_gate", action.get("signal")):
        raise ValueError("The live PR gate changed after planning. Refresh the queue.")
    if action["evidence"] and pr_evidence(normalized) != action["evidence"]:
        raise ValueError("PR evidence changed after planning. Refresh the queue.")
    return live


def run_recipe(action, timeout):
    recipe = action["recipe"][action["action"]]
    argv = recipe["argv"]
    if (not isinstance(argv, list) or not argv or any(not isinstance(arg, str) for arg in argv)
            or not Path(argv[0]).is_absolute()):
        raise ValueError("Trusted jobs need a fixed argument vector with an absolute executable")
    environment = recipe.get("environment", "local")
    if environment == "lima":
        vm = recipe["instance"]
        executable = Path(recipe["limactl"])
        if not executable.is_absolute() or not vm or vm.startswith("-"):
            raise ValueError("Lima jobs need an absolute limactl and trusted instance name")
        argv = [str(executable), "shell", vm, "--", *argv]
    elif environment != "local":
        raise ValueError("Unsupported job execution environment")
    result = subprocess.run(argv, input=json.dumps(action), capture_output=True, text=True,
                            cwd=recipe.get("cwd"), timeout=timeout, check=True)
    receipt = json.loads(result.stdout)
    if (receipt.get("outcome") not in RECIPE_OUTCOMES[action["action"]]
            or not isinstance(receipt.get("evidence"), str) or not receipt["evidence"].strip()
            or receipt.get("head") != action["head"]):
        raise ValueError("Job result does not match the action and observed head")
    if receipt["outcome"] == "candidate" and not FULL_REVISION.fullmatch(receipt.get("candidate", "")):
        raise ValueError("Repair job did not provide an exact candidate revision")
    if action.get("candidate") and receipt.get("candidate") != action["candidate"]:
        raise ValueError("Job result does not match the verified candidate")
    if receipt["outcome"] == "published":
        url = PR_URL.fullmatch(receipt.get("url", ""))
        if not url or url[1].casefold() != action["repository"].casefold():
            raise ValueError("Publishing job did not return a PR in the intended repository")
        remote = gh_json("pr", "view", receipt["url"], "--json", "headRefOid,state")
        if remote != {"headRefOid": action["candidate"], "state": "OPEN"}:
            raise ValueError("Published PR does not match the tested candidate")
    return receipt


def posts_realm_evidence(action):
    job = action.get("recipe", {}).get("publish", {})
    return (action["action"] == "publish" and action.get("head") and job.get("adapter") == "github_branch"
            and job.get("post_realm_evidence"))


def publish_branch(action, *, before_write=None):
    """Push the tested commit to an authorized branch and reconcile the GitHub PR."""
    job = action["recipe"]["publish"]
    repo, fork, branch = action["repository"], job["head_repository"], job["branch"]
    if not all(re.fullmatch(r"[\w.-]+/[\w.-]+", name) for name in (repo, fork)):
        raise ValueError("Expected exact GitHub repository names")
    candidate = action["candidate"]
    base = job["base"]
    if not FULL_REVISION.fullmatch(base) or not FULL_REVISION.fullmatch(candidate):
        raise ValueError("Publication needs exact base and candidate revisions")

    cwd = job["cwd"]
    subprocess.run(["git", "check-ref-format", f"refs/heads/{branch}"], cwd=cwd, check=True)
    subprocess.run(["git", "merge-base", "--is-ancestor", base, candidate], cwd=cwd, check=True)
    base_tip = gh_json("api", f"repos/{repo}/commits/{quote(job['base_branch'], safe='')}")["sha"]
    if base_tip != base:
        raise ValueError("Upstream base moved after candidate verification")

    _, _, errors = inspect_commits(cwd, base, candidate=candidate, **job.get("contributor", {}))
    if errors:
        raise ValueError("Contributor preflight failed: " + "; ".join(errors))

    url = action["id"] if action.get("head") else None
    proof = action.get("proof", {})
    if action["recipe"].get("verify_candidate", {}).get("adapter") == "test_realm":
        if proof.get("base") != base or proof.get("candidate") != candidate or not proof.get("realm_files"):
            raise ValueError("Publication needs test realm evidence for this base and candidate")
    files = proof.get("realm_files", {})
    body = upstream_realm_jobs.verified_file(files["body"]) if files and not url else None
    summary = None
    if url and job.get("post_realm_evidence"):
        if not files:
            raise ValueError("Posting a test realm summary requires verified evidence")
        summary = upstream_realm_jobs.verified_file(files["summary"])
    if url:
        _, number = PR_URL.fullmatch(url).groups()
        pr = gh_json("api", f"repos/{repo}/pulls/{number}")
        if (pr["state"] != "open" or pr["draft"] or pr["head"]["sha"] != action["head"]
                or pr["head"]["repo"]["full_name"].casefold() != fork.casefold()
                or pr["head"]["ref"] != branch or pr["base"]["ref"] != job["base_branch"]):
            raise ValueError("The configured publication branch does not match the open PR")
        subprocess.run(["git", "merge-base", "--is-ancestor", action["head"], candidate],
                       cwd=cwd, check=True)
    else:
        fork_repo = gh_json("api", f"repos/{fork}")
        parent = (fork_repo.get("parent") or {}).get("full_name", "")
        if fork.casefold() != repo.casefold() and parent.casefold() != repo.casefold():
            raise ValueError("Publication head repository is not the configured base or its fork")
        if not job["title"].strip() or not (body or Path(job["body_file"]).read_text()).strip():
            raise ValueError("New PR needs a reviewed title and body file")

    remote = f"git@github.com:{fork}.git"
    ref = f"refs/heads/{branch}"
    existing = subprocess.check_output(["git", "ls-remote", remote, ref], cwd=cwd,
                                       text=True, timeout=30).split()
    expected = action["head"] if url else None
    if (existing[0] if existing else None) != expected:
        raise ValueError("Publication branch changed or already exists")
    if before_write:
        before_write()
    subprocess.run(["git", "push", remote, f"{candidate}:{ref}"], cwd=cwd, timeout=60, check=True)

    if not url:
        head_ref = branch if fork.casefold() == repo.casefold() else f"{fork.split('/')[0]}:{branch}"
        argv = ["gh", "pr", "create", "-R", repo, "--base", job["base_branch"], "--head", head_ref,
                "--title", job["title"]]
        if before_write:
            before_write()
        if body is None:
            url = subprocess.check_output([*argv, "--body-file", job["body_file"]],
                                          text=True, timeout=60).strip()
        else:
            url = subprocess.run([*argv, "--body-file", "-"], input=body, capture_output=True,
                                 check=True, text=True, timeout=60).stdout.strip()
    result = gh_json("pr", "view", url, "--json", "state,headRefOid")
    if result != {"state": "OPEN", "headRefOid": candidate}:
        raise ValueError("GitHub did not confirm the verified published head")
    evidence = url
    if summary is not None:
        marker = f"<!-- adl-realm:{base}:{candidate} -->"
        author = gh_json("api", "user")["login"]
        pages = gh_json("api", "--paginate", "--slurp", f"repos/{repo}/issues/{number}/comments")
        previous = next((comment["html_url"] for page in pages for comment in page
                         if comment["user"]["login"] == author and marker in comment["body"]), None)
        if previous:
            evidence = previous
        else:
            if gh_json("pr", "view", url, "--json", "state,headRefOid") != result:
                raise ValueError("The PR changed before its verification summary could be posted")
            if before_write:
                before_write()
            evidence = subprocess.run(
                ["gh", "pr", "comment", url, "--body-file", "-"], input=f"{marker}\n{summary}",
                capture_output=True, check=True, text=True, timeout=60,
            ).stdout.strip()
            if not re.fullmatch(re.escape(url) + r"#issuecomment-[0-9]+", evidence):
                raise ValueError("GitHub did not return the verification comment URL")
    return {"outcome": "published", "candidate": candidate, "evidence": evidence, "url": url}


def execute(state, action, policy):
    kind = action["action"]
    if kind in {"repair", "publish", "outreach"} and (gate := contribution_gate(project_rules(state), action)):
        raise ValueError(gate)
    if action.get("issue") and kind in {"qualify", "verify", "repair", "verify_candidate", "publish"}:
        coverage = issue_coverage(action["issue"])
        if coverage["route"] != "eligible":
            return {"outcome": "blocked", "evidence": coverage.get("related_prs") or action["issue"],
                    "reason": f"Issue coverage: {coverage['reason']}", "issue_coverage": coverage}
    live = inspect(action) if action.get("head") else None
    if kind == "outreach":
        return {"outcome": "posted", "evidence": send(state, action["batch"])}
    if kind == "analyze_ci":
        failures = ci_failures(live["signals"])
        if not failures:
            raise ValueError("No failed checks remain on the current head")
        if all(re.search(r"\bcla\b|claassistant|contributor license", check["name"], re.IGNORECASE)
               for check in failures):
            return {"outcome": "external_gate", "evidence": failures,
                    "reason": "Contributor license agreement requires the author's action."}
        return {"outcome": "analyzed", "evidence": failures}

    if kind == "merge":
        review = live["review"]
        if review["action"] != "await_maintainer_merge" or review["merge_state"] != "CLEAN":
            raise ValueError("The live PR is not cleared to merge")
        permission = gh_json("repo", "view", action["repository"], "--json", "viewerPermission")
        if permission.get("viewerPermission") not in {"ADMIN", "MAINTAIN", "WRITE"}:
            raise ValueError("Authenticated account has no repository merge permission")
        method = policy["merge_repositories"][action["repository"].casefold()]
        if method not in {"merge", "squash", "rebase"}:
            raise ValueError("Unsupported merge method")
        subprocess.run(["gh", "pr", "merge", action["id"], "--" + method,
                        "--match-head-commit", action["head"]], timeout=60, check=True)
        result = gh_json("pr", "view", action["id"], "--json", "state,mergeCommit")
        if result["state"] != "MERGED" or not result["mergeCommit"]:
            raise ValueError("GitHub has not confirmed a merge commit")
        return {"outcome": "merged", "evidence": result["mergeCommit"]["oid"]}

    if kind == "publish" and action["recipe"]["publish"].get("adapter") == "github_branch":
        if (posts_realm_evidence(action)
                and "post_realm_evidence" not in policy.get("authorized_writes", [])):
            raise ValueError("Posting evidence on an existing PR requires policy authorization")
        return publish_branch(action)
    if action["recipe"][kind].get("adapter") == "test_realm":
        return upstream_realm_jobs.run(state, action)
    return run_recipe(action, policy.get("timeout_seconds", 600))


def cycle(state, policy, *, apply=False):
    path = state / RECEIPT_FILE
    with (state / ".autonomous-loop.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if apply and (state / "campaign.json").exists():
            raise ValueError("Managed campaign disables legacy dispatch. Use the campaign owner.")
        history = read(path, {})
        focus = read(state / "focus.json", {})
        if focus.get("review_at") and datetime.now(timezone.utc) >= datetime.fromisoformat(focus["review_at"]):
            return {"selected": None, "applied": False, "reason": "Campaign cutoff reached."}
        report = read(state / "next-steps.json", {"items": []})
        actions = plan(state, policy, report, history)
        write(state / "autonomous-loop-plan.json", actions)
        selected = next((row for row in actions if row["owner"] == "loop"), None)
        if not apply or selected is None:
            return {"selected": selected, "applied": False}
        receipt = {"decision": selected, "at": datetime.now(timezone.utc).isoformat()}
        history[selected["key"]] = receipt
        write(path, history)
        try:
            receipt["result"] = execute(state, selected, policy)
        except subprocess.TimeoutExpired:
            if selected["action"] not in WRITE_STAGES:
                receipt["result"] = {"outcome": "interrupted", "reason": "The local action timed out."}
                write(path, history)
            raise
        write(path, history)
        return {"selected": selected, "applied": True, "result": receipt["result"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    try:
        result = cycle(args.state, json.loads(args.policy.read_text()), apply=args.apply)
        if not args.quiet or result["applied"]:
            print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
