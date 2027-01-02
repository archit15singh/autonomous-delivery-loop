import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from delivery.test_realm import LimaRealm, check_config
from delivery.upstream_loop import execute, publish_branch, route
from delivery.upstream_realm_jobs import run, verified_file


BASE = "a" * 40
CANDIDATE = "b" * 40


class TestRealmTests(unittest.TestCase):
    def test_effective_lima_config_requires_pinned_image_and_no_host_integrations(self):
        image = {"arch": "aarch64", "digest": "sha256:" + "1" * 64}
        config = {"plain": True, "ssh": {}, "images": [image]}
        self.assertEqual(check_config(config, "aarch64"), [image])
        for key in ("mounts", "networks", "portForwards", "additionalDisks", "propagateProxyEnv"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "host integration"):
                check_config({**config, key: ["enabled"]}, "aarch64")
        with self.assertRaisesRegex(ValueError, "host integration"):
            check_config({**config, "ssh": {"forwardAgent": True}}, "aarch64")
        with self.assertRaisesRegex(ValueError, "pinned"):
            check_config({**config, "images": [{**image, "digest": ""}]}, "aarch64")

    def test_cleanup_or_guest_difference_invalidates_the_replay(self):
        realm = object.__new__(LimaRealm)
        guest = {"platform": "Linux", "git": "git 2", "images": ["digest"], "cleanup": "confirmed"}
        realm.evidence = {"guests": {"baseline": guest, "candidate": dict(guest)}}
        self.assertTrue(realm.verified)
        for change in ({"cleanup": "pending"}, {"platform": "Other"}, {"error": "TimeoutExpired"}):
            realm.evidence["guests"]["candidate"] = {**guest, **change}
            self.assertFalse(realm.verified)

    @patch("delivery.upstream_realm_jobs.prepare")
    def test_candidate_job_rejects_a_different_revision_before_provisioning(self, prepare):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            contract = state / "contract.json"
            contract.write_text(json.dumps({"base": BASE, "candidate": "c" * 40}))
            job = {"adapter": "test_realm", "repo": root, "contract": str(contract)}
            action = {"action": "verify_candidate", "base": BASE, "candidate": CANDIDATE,
                      "key": "action", "recipe": {"verify_candidate": job}}
            with self.assertRaisesRegex(ValueError, "planned base and candidate"):
                run(state, action)
        prepare.assert_not_called()

    @patch("delivery.upstream_realm_jobs.repair")
    def test_realm_repair_requires_failure_evidence_for_the_same_revision(self, repair):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            contract = state / "contract.json"
            contract.write_text(json.dumps({"revision": BASE}))
            job = {"adapter": "test_realm", "repo": root, "contract": str(contract), "revision": BASE}
            action = {"action": "repair", "head": None, "key": "repair", "recipe": {"repair": job},
                      "proof": {"backend": "lima", "outcome": "reproduced", "revision": CANDIDATE}}
            with self.assertRaisesRegex(ValueError, "same revision"):
                run(state, action)
            repair.assert_not_called()
            def complete(repo, plan, output, template):
                output.mkdir()
                return {"candidate": CANDIDATE}

            repair.side_effect = complete
            action["proof"]["revision"] = BASE
            self.assertEqual(run(state, action)["candidate"], CANDIDATE)

    def test_host_results_do_not_satisfy_the_new_vm_gate(self):
        item = {"id": "proposal:fixture", "kind": "proposal", "repository": "example/repo",
                "owner": "contributor", "state": "qualified", "next": "Reproduce."}
        jobs = {item["id"]: {"verify": {"adapter": "test_realm"}, "repair": {}}}
        history = {"qualify": {"outcome": "qualified"}, "verify": {"outcome": "reproduced"}}
        self.assertEqual(route(item, {"jobs": jobs}, history, {})["action"], "verify")
        history["verify"].update(backend="lima", evidence="receipt.json")
        repair = route(item, {"jobs": jobs}, history, {})
        self.assertEqual(repair["action"], "repair")
        self.assertEqual(repair["proof"]["evidence"], "receipt.json")

    @patch("delivery.upstream_loop.inspect_commits", return_value=(CANDIDATE, 1, []))
    @patch("delivery.upstream_loop.gh_json")
    @patch("delivery.upstream_loop.subprocess.check_output", return_value="")
    @patch("delivery.upstream_loop.subprocess.run")
    def test_new_pr_contains_the_verified_vm_evidence(self, command, remote, github, check):
        url = "https://github.com/example/repo/pull/42"
        github.side_effect = [{"sha": BASE}, {}, {"state": "OPEN", "headRefOid": CANDIDATE}]
        command.return_value.stdout = url
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "pr.md"
            raw = b"Reviewed body with VM evidence"
            path.write_bytes(raw)
            proof = {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}
            action = {"action": "publish", "repository": "example/repo", "candidate": CANDIDATE,
                      "proof": {"candidate": CANDIDATE, "base": BASE, "realm_files": {"body": proof}},
                      "recipe": {"verify_candidate": {"adapter": "test_realm"}, "publish": {
                          "head_repository": "example/repo", "base_branch": "main", "base": BASE,
                          "branch": "fix", "cwd": root, "title": "Fix the problem"}}}
            self.assertEqual(publish_branch(action)["url"], url)
            check.assert_called_once_with(root, BASE, candidate=CANDIDATE)
            self.assertEqual(command.call_args.kwargs["input"], raw.decode())
            path.write_text("Changed")
            with self.assertRaisesRegex(ValueError, "changed after verification"):
                verified_file(proof)

    @patch("delivery.upstream_loop.publish_branch")
    @patch("delivery.upstream_loop.inspect")
    def test_existing_pr_evidence_needs_separate_authorization(self, inspect, publish):
        action = {"action": "publish", "head": BASE,
                  "recipe": {"publish": {"adapter": "github_branch", "post_realm_evidence": True}}}
        with self.assertRaisesRegex(ValueError, "requires policy authorization"):
            execute(None, action, {"authorized_writes": ["publish"]})
        publish.assert_not_called()
