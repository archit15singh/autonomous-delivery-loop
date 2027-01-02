from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from delivery import contribution_trust, factory_issue
from delivery.proof import origin, render


HEAD, BASE, MERGE = "a" * 40, "b" * 40, "c" * 40
PR = "https://github.com/example/repo/pull/"


def replay(status="verified", head=HEAD, base=BASE):
    return {"status": status, "head": head, "base": base}


def record(number, **parts):
    return {"url": PR + str(number), "head": HEAD, "base": BASE, "state": "OPEN",
            "action": "checks_passed", **parts}


def fact(number, revision, kind):
    return {"pr": PR + str(number), "revision": revision, "kind": kind,
            "evidence": PR + str(number) + "#issuecomment-1", "summary": "Reviewed evidence"}


class TrustTest(unittest.TestCase):
    def test_operator_actions_and_github_waits_remain_distinct(self):
        report = contribution_trust.report([
            record(1, action="await_approval", review={"action": "await_approval"}),
            record(2, action="inspect_missing_evidence", local_replay=replay(),
                   review={"action": "inspect_missing_evidence"}),
            record(3, review={"action": "await_maintainer_merge"}),
            record(4, state="CLOSED"),
            {"url": PR + "5", "state": "OPEN"},
        ])
        self.assertEqual(report["open_gate_counts"], {
            "ci": {"await_approval": 1, "inspect_missing_evidence": 1, "checks_passed": 1, "unknown": 1},
            "review": {"await_approval": 1, "inspect_missing_evidence": 1, "await_maintainer_merge": 1,
                       "unknown": 1},
        })
        self.assertEqual(report["open_with_exact_replay"], 1)
        self.assertEqual(report["queue"], [])
        contribution = report["contributions"][1]
        self.assertTrue(contribution["exact_replay"])
        self.assertEqual(contribution["ci_action"], "inspect_missing_evidence")
        self.assertEqual(contribution["public_action"], "human_approval_required")

    def test_confirmed_maintainer_feedback_precedes_ci_and_bot_feedback_stays_separate(self):
        def request(participant, head=HEAD):
            return {"url": PR + "9#review", "head": head, "participant": participant,
                    "association": "MEMBER", "state": "CHANGES_REQUESTED"}

        report = contribution_trust.report([
            record(1, action="investigate_failure"),
            record(2, review={"decision": "CHANGES_REQUESTED", "reviews": [request("bot")]}),
            record(3, review={"decision": "CHANGES_REQUESTED", "reviews": [request("human", BASE)]}),
            record(4, review={"decision": "CHANGES_REQUESTED", "reviews": [request("human")]}),
        ])
        self.assertEqual(report["maintainer_feedback_open"], 1)
        self.assertEqual([item["pr"] for item in report["queue"]], [PR + "4", PR + "1"])

    def test_operator_agreements_and_drafts_are_visible_while_code_failures_keep_priority(self):
        cla = {"name": "CLA gate", "state": "failure", "url": PR + "1#check"}
        windows = {"name": "Windows tests", "state": "failure", "url": PR + "2#check"}
        result = contribution_trust.report([
            record(1, action="investigate_failure", signals=[cla]),
            record(2, action="investigate_failure", signals=[cla, windows]),
            record(3, review={"action": "complete_draft_requirements"}),
            record(4, action="investigate_failure", signals=[{**windows, "name": "Class tests"}]),
            record(5, state="CLOSED", signals=[cla]),
            record(6, action="await_approval", signals=[
                {**cla, "name": "verification/cla-signed", "state": "error"},
            ]),
        ])
        self.assertEqual(result["contributor_agreements_open"], 3)
        self.assertEqual([(row["pr"], row["next"]) for row in result["queue"]], [
            (PR + "2", "diagnose_ci"), (PR + "4", "diagnose_ci"),
            (PR + "1", "review_contributor_agreement"), (PR + "6", "review_contributor_agreement"),
            (PR + "3", "review_draft_requirements"),
        ])

    def test_upstream_ci_dependency_only_covers_the_reviewed_failures(self):
        runner = {"name": "Windows", "url": PR + "1#run", "state": "failure"}
        other = {"name": "Lint", "url": PR + "1#later", "state": "failure"}
        note = {**fact(1, HEAD, "upstream_ci_dependency"), "evidence": PR + "2",
                "covered_checks": [runner["url"]]}
        pending = record(1, action="investigate_failure", signals=[runner])
        self.assertEqual(contribution_trust.report([pending], [note])["queue"][0]["next"],
                         "track_upstream_ci_dependency")
        changed = {**pending, "signals": [runner, other]}
        self.assertEqual(contribution_trust.report([changed], [note])["queue"][0]["next"], "diagnose_ci")
        with self.assertRaisesRegex(ValueError, "exact contribution"):
            contribution_trust.report([{**pending, "head": BASE}], [note])

    def test_shared_ci_fix_merge_requeues_affected_pr_without_counting_dependency_as_a_contribution(self):
        check = {"name": "Windows", "url": PR + "1#run", "state": "failure"}
        note = {**fact(1, HEAD, "upstream_ci_dependency"), "evidence": PR + "2",
                "covered_checks": [check["url"]]}
        pending = record(1, action="investigate_failure", signals=[check])
        merged = record(2, state="MERGED", merge_commit=MERGE, merged_at="2026-01-01T10:00:00+00:00")
        cases = [(record(2), "track_upstream_ci_dependency"), (record(2, state="CLOSED"), "diagnose_ci"),
                 ({**merged, "merge_commit": None}, "diagnose_ci"), (merged, "recheck_after_upstream_ci_merge")]
        for observation, expected in cases:
            with self.subTest(expected=expected):
                report = contribution_trust.report([pending], [note], dependencies=[observation])
                self.assertEqual(report["queue"][0]["next"], expected)
                self.assertEqual(report["counts"], {"OPEN": 1})

    def test_merge_alone_does_not_claim_significance_or_ownership(self):
        merged = {"state": "MERGED", "merge_commit": MERGE, "merged_at": "2026-01-02T10:00:00+00:00"}
        rows = [record(1, **merged, local_replay=replay()), record(2, **merged, local_replay=replay(base=HEAD)),
                record(3, state="CLOSED"), record(4)]
        facts = [fact(1, HEAD, "substantial"), fact(1, MERGE, "post_merge_check"), fact(2, HEAD, "substantial")]
        report = contribution_trust.report(rows, facts)
        self.assertEqual((report["external_merges_confirmed"], report["substantial_verified_merges"]), (2, 1))
        self.assertEqual((report["post_merge_checks_observed"], report["adoption_observed"]), (1, 0))
        self.assertEqual(contribution_trust.draft(report, PR + "4")["status"], "submitted")
        with self.assertRaises(ValueError):
            contribution_trust.report(rows, [fact(1, HEAD, "adoption")])

    def test_post_merge_log_binds_merge_and_observed_revision_and_detects_edits(self):
        rows = [record(1, state="MERGED", merge_commit=MERGE, merged_at="2026-01-02T10:00:00+00:00")]
        with TemporaryDirectory() as folder:
            log = Path(folder) / "maintain.log"
            content = f"merge={MERGE} current={HEAD}\nThree local checks passed.\n".encode()
            log.write_bytes(content)
            evidence = {"file": log.name, "sha256": sha256(content).hexdigest(), "observed_revision": HEAD}
            note = {**fact(1, MERGE, "post_merge_check"), "local_evidence": evidence}
            self.assertEqual(contribution_trust.report(rows, [note], evidence_root=log.parent)
                             ["post_merge_checks_observed"], 1)
            note["local_evidence"] = {**evidence, "observed_revision": BASE}
            with self.assertRaisesRegex(ValueError, "wrong merge or observed revision"):
                contribution_trust.report(rows, [note], evidence_root=log.parent)
            note["local_evidence"] = evidence
            log.write_bytes(content + b"changed")
            with self.assertRaisesRegex(ValueError, "digest disagrees"):
                contribution_trust.report(rows, [note], evidence_root=log.parent)

    def test_post_merge_maintenance_returns_to_queue_when_observation_ages_out(self):
        rows = [record(1, state="MERGED", merge_commit=MERGE, merged_at="2026-01-01T10:00:00+00:00")]
        with TemporaryDirectory() as folder:
            log = Path(folder) / "maintain.log"
            content = f"merge={MERGE} current={HEAD}\nChecks passed.\n".encode()
            log.write_bytes(content)
            evidence = {"file": log.name, "sha256": sha256(content).hexdigest(), "observed_revision": HEAD,
                        "observed_at": "2026-01-02T10:00:00+00:00"}
            note = {**fact(1, MERGE, "post_merge_check"), "local_evidence": evidence}
            fresh = contribution_trust.report(rows, [note], evidence_root=log.parent, maintenance_days=10,
                                              as_of="2026-01-12T09:59:59+00:00")
            self.assertEqual(fresh["post_merge_checks_recent"], 1)
            self.assertEqual(fresh["queue"], [])
            due = contribution_trust.report(rows, [note], evidence_root=log.parent, maintenance_days=10,
                                            as_of="2026-01-12T10:00:00+00:00")
            self.assertEqual(due["post_merge_checks_recent"], 0)
            self.assertEqual(due["post_merge_checks_observed"], 1)
            self.assertEqual(due["queue"][0]["next"], "refresh_maintenance_check")

    def test_exact_draft_mismatch_never_touches_github(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("baseline.json", "candidate.json"):
                (root / name).write_text(json.dumps({"probes": [{"passed": True}]}))
            plan = {"number": 1, "base": BASE, "spec_sha256": "d" * 64, "issue": "reviewed"}
            intent, _ = factory_issue.draft_publication(root, plan, HEAD)
            (root / "candidate.json").write_text(json.dumps({"probes": [{"passed": False}]}))
            with patch.object(factory_issue, "git") as remote:
                with self.assertRaisesRegex(ValueError, "differs from the approved"):
                    factory_issue.publish(root, root, plan, HEAD, approved=intent)
                remote.assert_not_called()

    def test_existing_draft_requires_approved_content_and_never_pushes_on_recovery(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("baseline.json", "candidate.json"):
                (root / name).write_text(json.dumps({"probes": [{"passed": True}]}))
            plan = {"number": 1, "base": BASE, "spec_sha256": "d" * 64, "issue": "reviewed"}
            intent, body = factory_issue.draft_publication(root, plan, HEAD)
            url = PR + "9"
            exact = {"url": url, "headRefOid": HEAD, "baseRefOid": BASE, "isDraft": True,
                     "state": "OPEN", "title": intent["title"], "body": body}
            for returned in ({**exact, "body": body + "edited"}, {**exact, "state": "CLOSED"}, exact):
                with (
                    patch.object(factory_issue, "gh_json", side_effect=[[{"url": url}], returned]),
                    patch.object(factory_issue, "git") as remote,
                    patch.object(factory_issue.subprocess, "check_output") as create,
                ):
                    if returned == exact:
                        self.assertEqual(factory_issue.publish(root, root, plan, HEAD, approved=intent), url)
                    else:
                        with self.assertRaisesRegex(ValueError, "approved identity and content"):
                            factory_issue.publish(root, root, plan, HEAD, approved=intent)
                    remote.assert_not_called()
                    create.assert_not_called()

    def test_receipt_report_escapes_untrusted_html_and_rejects_remote_http(self):
        body = {"revision": HEAD, "verdict": "inconclusive", "reason": "<script>",
                "ci": None, "contract_sha256": "d" * 64, "probes": []}
        self.assertIn("&lt;script&gt;", render({"receipt": body}))
        self.assertNotIn("<script>", render({"receipt": body}))
        with self.assertRaises(ValueError):
            origin("http://example.invalid")

    def test_generation_approval_does_not_authorize_opening_a_draft(self):
        from contextlib import nullcontext

        with TemporaryDirectory() as folder:
            root = Path(folder)
            plan = {"number": 1, "issue": "reviewed", "base": BASE, "spec_sha256": "d" * 64}
            generation = root / "generation.json"
            generation.write_text(json.dumps({"plan": plan, "operator": "owner"}))
            for name in ("baseline.json", "candidate.json"):
                (root / name).write_text(json.dumps({"probes": [{"passed": True}]}))

            def run(publication=None):
                return factory_issue.run_issue(root, "reviewed", root / "spec.json", generation,
                    root / "ledger.db", root, None, 10, publication_approval=publication)

            with (
                patch.object(factory_issue, "issue_plan", return_value=plan),
                patch.object(factory_issue, "gh_json", side_effect=lambda *args:
                             {"login": "owner"} if args[-1] == "user" else {"permissions": {"push": True}}),
                patch.object(factory_issue, "running_definition", return_value={"revision": BASE}),
                patch.object(factory_issue.sys, "platform", "darwin"),
                patch.object(factory_issue, "locked_attempt", side_effect=lambda *_args:
                             nullcontext(factory_issue.IssueAttempt(1, root, HEAD))),
                patch.object(factory_issue, "publish") as publish,
            ):
                pending = run()
                self.assertEqual(pending["state"], "waiting_for_publication_approval")
                stale = root / "stale.json"
                stale.write_text(json.dumps({"operator": "owner", "intent": {**pending["intent"], "candidate": MERGE}}))
                self.assertEqual(run(stale)["state"], "stale_publication_approval")
                publish.assert_not_called()
