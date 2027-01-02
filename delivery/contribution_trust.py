"""Prepare a read-only upstream trust and ownership report from reviewed evidence."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest
from pathlib import Path
import re

from .github import OWNER_REPO, PR_URL
from .revisions import FULL_REVISION
from .upstream_ci import FAILED, REPO_AFFILIATION


FACTS = {"substantial", "avoidable_rework", "maintainer_decision", "post_merge_check", "adoption", "upstream_ci_dependency"}


def timestamps(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("use a timezone-aware date")
    return stamp


def check_local_evidence(fact, root):
    evidence = fact["local_evidence"]
    if (fact["kind"] != "post_merge_check" or root is None
            or not isinstance(evidence, dict)
            or evidence.keys() - {"observed_at"} != {"file", "sha256", "observed_revision"}
            or not all(isinstance(value, str) for value in evidence.values())
            or not re.fullmatch(r"[a-zA-Z0-9_-]+[.]log", evidence["file"])
            or not re.fullmatch(r"[a-f0-9]{64}", evidence["sha256"])
            or not FULL_REVISION.fullmatch(evidence["observed_revision"])):
        raise ValueError("local maintenance evidence requires a log, digest and observed revision")
    if "observed_at" in evidence:
        timestamps(evidence["observed_at"])
    log = Path(root) / evidence["file"]
    if log.is_symlink() or not log.is_file():
        raise ValueError("local maintenance evidence is missing")
    with log.open("rb") as stream:
        identity = f"merge={fact['revision']} current={evidence['observed_revision']}".encode()
        if stream.readline(100).strip() != identity:
            raise ValueError("local maintenance evidence has the wrong merge or observed revision")
        stream.seek(0)
        if file_digest(stream, "sha256").hexdigest() != evidence["sha256"]:
            raise ValueError("local maintenance evidence digest disagrees")


def rows_by_url(records, facts, evidence_root, *, reconcile):
    snapshots = {}
    for item in records:
        url = item["url"]
        match = PR_URL.fullmatch(url)
        if match is None or url.lower() in snapshots:
            raise ValueError("trust report requires one snapshot per exact GitHub PR URL")
        if match[1].lower() != OWNER_REPO:
            snapshots[url.lower()] = item
    joined = {url: {} for url in snapshots}
    stale = []
    for fact in facts:
        if (fact.keys() - {"local_evidence", "covered_checks"} != {"pr", "revision", "kind", "evidence", "summary"}
                or fact["kind"] not in FACTS or not fact["summary"].strip()
                or not fact["evidence"].startswith("https://")):
            raise ValueError("reviewed facts require exact revision, type, HTTPS evidence and summary")
        url = fact["pr"].lower()
        item = snapshots.get(url)
        if item is None:
            raise ValueError("reviewed fact is outside the observed upstream portfolio")
        expected = item.get("merge_commit") if fact["kind"] in {"post_merge_check", "adoption"} else item.get("head")
        if not FULL_REVISION.fullmatch(fact["revision"]):
            raise ValueError("reviewed fact requires a full Git revision")
        if fact["revision"] != expected:
            if not reconcile:
                raise ValueError("reviewed fact does not match this exact contribution")
            stale.append({"pr": fact["pr"], "kind": fact["kind"], "reviewed_revision": fact["revision"],
                          "observed_revision": expected, "reason": "revision_changed" if expected else "unavailable"})
            continue
        if fact["kind"] in joined[url]:
            raise ValueError("reviewed facts require one current entry per kind")
        covered = fact.get("covered_checks")
        if fact["kind"] == "upstream_ci_dependency":
            match = PR_URL.fullmatch(fact["evidence"])
            if (match is None or match[1].lower() != PR_URL.fullmatch(item["url"])[1].lower()
                    or fact["evidence"].lower() == url or not isinstance(covered, list) or not covered
                    or any(not isinstance(check, str) or not check.startswith("https://") for check in covered)):
                raise ValueError("shared CI evidence requires a different upstream PR and exact check URLs")
        elif "covered_checks" in fact:
            raise ValueError("only upstream CI dependencies cover check URLs")
        if "local_evidence" in fact:
            check_local_evidence(fact, evidence_root)
        joined[url][fact["kind"]] = fact
    return snapshots, joined, stale


def affiliated_requests(review, head):
    def maintainers(entries):
        return [row["url"] for row in entries if row.get("url") and row.get("participant") == "human"
                and row.get("association") in REPO_AFFILIATION]

    requests = [row for row in review.get("reviews", [])
                if row.get("state") == "CHANGES_REQUESTED" and row.get("head") == head
                and review.get("decision") == "CHANGES_REQUESTED"]
    threads = [row for row in review.get("unresolved_threads", []) if row.get("outdated") is False]
    return sorted(set(maintainers(requests) + maintainers(threads)))


def contributor_agreement_checks(signals):
    return [check for check in signals
            if re.sub(r"[^a-z0-9]", "", check["name"].lower()) in {
                "claassistant", "clagate", "licensecla", "contributorlicenseagreement", "verificationclasigned", "cla"
            } and check["state"] in FAILED | {"error", "pending", "action_required"}]


def report(records, facts=(), *, as_of=None, idle_days=30, maintenance_days=30, evidence_root=None,
           dependencies=(), reconcile=False):
    if type(idle_days) is not int or not 1 <= idle_days <= 365:
        raise ValueError("idle days must be in 1–365")
    if type(maintenance_days) is not int or not 1 <= maintenance_days <= 365:
        raise ValueError("maintenance days must be in 1–365")
    now = timestamps(as_of) if as_of else datetime.now(timezone.utc)
    snapshots, reviewed, stale = rows_by_url(records, facts, evidence_root, reconcile=reconcile)
    upstream = {}
    for observation in dependencies:
        url = observation["url"].lower()
        if not PR_URL.fullmatch(url) or url in upstream:
            raise ValueError("dependency snapshot requires distinct upstream PR URLs")
        upstream[url] = observation
    rows = []
    for key, raw in sorted(snapshots.items()):
        review = raw.get("review", {})
        head, base = raw.get("head"), raw.get("base")
        state = raw.get("state", "UNKNOWN")
        known_merge = (state == "MERGED" and raw.get("merged_at") and
                       FULL_REVISION.fullmatch(raw.get("merge_commit") or ""))
        evidence = raw.get("local_replay", {})
        exact = (evidence.get("status") == "verified" and evidence.get("head") == head
                 and evidence.get("base") == base and bool(FULL_REVISION.fullmatch(head or ""))
                 and bool(FULL_REVISION.fullmatch(base or "")))
        notes = reviewed[key]
        official = affiliated_requests(review, head) if state == "OPEN" else []
        updated = raw.get("updated_at")
        days = (now - timestamps(updated)).days if updated else None
        maintenance = notes.get("post_merge_check")
        observed_at = (maintenance or {}).get("local_evidence", {}).get("observed_at")
        maintenance_age = now - timestamps(observed_at) if observed_at else None
        maintenance_recent = (maintenance_age is not None
                              and 0 <= maintenance_age.total_seconds() < maintenance_days * 86400)
        signals = raw.get("signals", [])
        agreement = contributor_agreement_checks(signals) if state == "OPEN" else []
        agreement_names = {check["name"] for check in agreement}
        other_failures = [check for check in signals if check["state"] in FAILED
                          and check["name"] not in agreement_names]
        dependency = notes.get("upstream_ci_dependency", {})
        observed = upstream.get(dependency.get("evidence", "").lower(), {})
        dependency_state = observed.get("state")
        dependency_merged = (dependency_state == "MERGED" and observed.get("merged_at")
                             and FULL_REVISION.fullmatch(observed.get("merge_commit") or ""))
        covered = set(dependency.get("covered_checks", []))
        known_dependency = bool(other_failures) and all(check["url"] in covered for check in other_failures)
        label = "observe"
        if official:
            label = "prepare_maintainer_response"
        elif state == "OPEN" and known_dependency:
            if dependency_merged:
                label = "recheck_after_upstream_ci_merge"
            elif dependency_state == "CLOSED" or dependency_state == "MERGED":
                label = "diagnose_ci"
            else:
                label = "track_upstream_ci_dependency"
        elif state == "OPEN" and raw.get("action") == "investigate_failure" and (other_failures or not agreement):
            label = "diagnose_ci"
        elif agreement:
            label = "review_contributor_agreement"
        elif state == "OPEN" and review.get("action") == "complete_draft_requirements":
            label = "review_draft_requirements"
        elif state == "OPEN" and review.get("action") in {"resolve_conflicts", "check_branch_update"}:
            label = "prepare_branch_repair"
        elif raw.get("action") == "lookup_failed" or review.get("action") == "lookup_failed":
            label = "refresh_github_evidence"
        elif known_merge and maintenance is None:
            label = "consider_maintenance_check"
        elif known_merge and not maintenance_recent:
            label = "refresh_maintenance_check"
        rows.append({"pr": raw["url"], "head": head, "base": base, "state": state,
                     "ci_action": raw.get("action") or "unknown",
                     "review_action": review.get("action") or "unknown",
                     "merge_commit": raw.get("merge_commit") if known_merge else None,
                     "exact_replay": exact, "maintainer_feedback": official,
                     "last_updated_days": days, "idle_open": state == "OPEN" and days is not None
                     and days >= idle_days and label == "observe", "reviewed": notes,
                     "maintenance_recent": maintenance_recent,
                     "contributor_agreement_checks": agreement,
                     "upstream_ci_dependency_state": dependency_state,
                     "next": label, "public_action": "human_approval_required"})
    order = {"prepare_maintainer_response": 0, "diagnose_ci": 1, "recheck_after_upstream_ci_merge": 2,
             "prepare_branch_repair": 3, "track_upstream_ci_dependency": 4, "review_contributor_agreement": 5,
             "review_draft_requirements": 6, "refresh_github_evidence": 7,
             "consider_maintenance_check": 8, "refresh_maintenance_check": 9}
    counts = Counter(row["state"] for row in rows)
    open_rows = [row for row in rows if row["state"] == "OPEN"]
    open_gate_counts = {
        "ci": dict(Counter(row["ci_action"] for row in open_rows)),
        "review": dict(Counter(row["review_action"] for row in open_rows)),
    }
    accepted = [row for row in rows if row["merge_commit"]]
    return {"as_of": now.isoformat(), "counts": dict(counts), "open_gate_counts": open_gate_counts,
            "stale_facts": stale, "external_merges_confirmed": len(accepted),
            "substantial_verified_merges": sum(row["exact_replay"] and "substantial" in row["reviewed"] for row in accepted),
            "merged_substance_unassessed": sum("substantial" not in row["reviewed"] for row in accepted),
            "open_with_exact_replay": sum(row["exact_replay"] for row in open_rows),
            "exact_replay_coverage": sum(row["exact_replay"] for row in rows),
            "contributor_agreements_open": sum(bool(row["contributor_agreement_checks"]) for row in rows),
            "maintainer_feedback_open": sum(bool(row["maintainer_feedback"]) for row in rows),
            "avoidable_rework_observed": sum("avoidable_rework" in row["reviewed"] for row in rows),
            "post_merge_checks_observed": sum("post_merge_check" in row["reviewed"] for row in accepted),
            "post_merge_checks_recent": sum(row["maintenance_recent"] for row in accepted),
            "adoption_observed": sum("adoption" in row["reviewed"] for row in accepted),
            "idle_open_observed": sum(row["idle_open"] for row in rows),
            "idle_open_unknown": sum(row["state"] == "OPEN" and row["last_updated_days"] is None for row in rows),
            "queue": sorted((row for row in rows if row["next"] in order), key=lambda row: (order[row["next"]], row["pr"])),
            "contributions": rows}


def draft(trust, pr):
    row = next((item for item in trust["contributions"] if item["pr"].lower() == pr.lower()), None)
    if row is None:
        raise ValueError("select a PR from the contribution report")
    notes = row["reviewed"]
    return {"publication": "draft_for_human_review", "pr": row["pr"],
            "status": "accepted_upstream" if row["merge_commit"] else
                      "submitted" if row["state"] == "OPEN" else "closed_or_unconfirmed",
            "candidate": row["head"], "merge_commit": row["merge_commit"],
            "independent_verification": "exact replay passed" if row["exact_replay"] else "exact replay evidence unavailable",
            "engineering": notes.get("substantial"), "maintainer_decision": notes.get("maintainer_decision"),
            "post_merge_check": notes.get("post_merge_check"), "adoption": notes.get("adoption"),
            "case_study_outline": ["Problem and impact", "Constraints and design trade-offs",
                                   "Independent reproduction and regression controls", "Upstream and maintenance outcome"],
            "writing_angle": "Explain the engineering decision and its verification using this PR and the linked evidence."}
