from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from delivery import campaign, linkedin
from delivery.upstream_next import write


URL = "https://github.com/team/project/pull/17"
PROFILE = "https://www.linkedin.com/in/example/"


class LinkedInTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name).resolve()
        self.folder = self.state / "draft"
        now = datetime.now(timezone.utc)
        self.focus = dict(started_at=(now - timedelta(days=1)).isoformat(),
                          review_at=(now + timedelta(days=1)).isoformat(),
                          repositories=[{"repository": "team/project"}])
        write(self.state / "focus.json", self.focus)
        write(self.state / "proposals.json", {"example": dict(pr=URL, state="published")})
        (self.state / "authorization.md").write_text("Test fixture")
        self.control = dict(status="running", run_id="test", authority=campaign.authority(self.state, self.focus))
        write(self.state / "campaign.json", self.control)
        pointer = self.state / "pointer"
        write(pointer, str(self.state))
        self.enterContext(patch.object(campaign, "POINTER", pointer))
        self.enterContext(patch.dict("os.environ", ADL_RUN_ID="test"))
        self.pr = dict(html_url=URL, base=dict(repo=dict(visibility="public")), merged=True,
                       merged_at=now.isoformat(), merge_commit_sha="a"*40, title="Fix",
                       user=dict(login="dev"), head=dict(sha="b"*40))
        self.enterContext(patch.object(linkedin, "gh_json", return_value=self.pr))
        self.enterContext(patch.object(linkedin, "screenshots", return_value=[b"example", b"reply"]))
        linkedin.package(self.folder, URL, PROFILE, 42)
        for name in ("post.txt", "1.alt.txt", "2.alt.txt"):
            (self.folder / name).write_text(name)
        self.fingerprint = linkedin.preview(self.folder)["fingerprint"]

    def reserve(self):
        return linkedin.reserve(self.folder, self.fingerprint, "test approval")

    def test_private_or_unmerged(self):
        self.pr["merged"] = False
        with self.assertRaises(ValueError):
            linkedin.source(URL)
        self.pr["merged"] = True
        self.pr["base"]["repo"]["visibility"] = "private"
        with self.assertRaises(ValueError):
            linkedin.source(URL)

    def test_approval_covers_copy_images_and_alt(self):
        for name in ("post.txt", "1.png", "2.alt.txt", "2.png"):
            path = self.folder / name
            original = path.read_bytes()
            path.write_text("edited")
            with self.assertRaisesRegex(ValueError, "approval"):
                self.reserve()
            path.write_bytes(original)
        self.pr["head"]["sha"] = "c"*40
        with self.assertRaisesRegex(ValueError, "changed"):
            self.reserve()

    def test_ownership_and_scope(self):
        write(self.state / "campaign.json", dict(self.control, status="paused"))
        with self.assertRaisesRegex(ValueError, "ownership"):
            self.reserve()
        write(self.state / "campaign.json", self.control)
        write(self.state / "proposals.json", {})
        with self.assertRaisesRegex(ValueError, "contribution"):
            self.reserve()

    def test_recovery_and_duplicate(self):
        self.reserve()
        with self.assertRaisesRegex(ValueError, "reconcile"):
            self.reserve()
        with self.assertRaises(ValueError):
            linkedin.receipt(self.folder, PROFILE)
        link = "https://www.linkedin.com/feed/update/urn:li:activity:123/"
        self.assertEqual(linkedin.receipt(self.folder, link)["permalink"], link)
        with self.assertRaises(ValueError):
            linkedin.receipt(self.folder, link)
        with self.assertRaises(ValueError):
            self.reserve()
