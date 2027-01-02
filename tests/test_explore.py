from unittest import TestCase
from unittest.mock import patch

from delivery.explore import compare, discover


class ExplorationTests(TestCase):
    def test_search_is_public_outside_scope_and_deduplicated(self):
        def issue(repo, **changes):
            return dict(html_url=f"https://github.com/{repo}/issues/1", title="Regression",
                        state="open", assignees=[], locked=False, updated_at="2027-01-01",
                        body=None, labels=[]) | changes

        rows = [issue("New/A"), issue("new/a"), issue("New/B", labels=[dict(name="help wanted")]),
                issue("New/C", assignees=["someone"]), issue("New/D", locked=True),
                issue("Held/A"), issue("Known/A"), issue("Owner/Blocked"), issue("New/E", state="closed")]
        response = dict(total_count=2500, incomplete_results=False, items=rows)
        with patch("delivery.explore.gh_json", return_value=response) as api:
            result = discover(["regression", "bug"], {"held", "known/a", "owner/blocked"})
            self.assertEqual(api.call_count, 2)
            self.assertIn("is:public is:issue is:open", " ".join(api.call_args.args))
            self.assertTrue(result["searches"][0]["narrow_search"])
            self.assertEqual(result["searches"][0]["next_page"], 2)
            leads = result["opportunities"]
            self.assertEqual([r["issue"] for r in leads], ["https://github.com/New/B/issues/1",
                                                           "https://github.com/new/a/issues/1"])
            with self.assertRaises(ValueError):
                discover(["is:private"], set())

    def test_compare_preserves_scope_and_uses_evidence(self):
        url = "https://github.com/Outside/Project/issues/7"
        ratings = dict(reputation=3, ai_infrastructure=4, acceptance=5, depth=5,
                       responsiveness=4, reproducibility=4)
        lead = dict(ratings=ratings, evidence="maintainer request", work_type="implementation")
        tracked = [dict(issue="https://github.com/org/repo/issues/1", priority="substantial", score=80)]
        result = compare({url: lead}, set(), tracked)
        self.assertEqual([r["score"] for r in result], [86, 80])
        self.assertEqual([r["tracked"] for r in result], [False, True])
        self.assertNotIn("tracked", tracked[0])
        second = url[:-1] + "8"
        shorter = lead | dict(estimated_minutes=20, test_evidence="  ")
        self.assertEqual(compare({url: lead, second: shorter}, set(), [])[0]["issue"], second)
        self.assertFalse(compare({url: lead}, {"outside"}, []))
        self.assertFalse(compare({url: lead}, {"outside/project"}, []))
        with self.assertRaises(ValueError):
            compare({url: lead | dict(evidence="")}, set(), [])
        ratings["acceptance"] = 0
        self.assertFalse(compare({url: lead}, set(), []))
