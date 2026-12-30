from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

from delivery.survival import report


MERGED = "2026-01-01T00:00:00Z"
SHA = "a" * 40
ROW = dict(url="https://github.com/a/b/pull/1", merged_at=MERGED, commit=SHA)
AUDIT = dict(repositories=[dict(repository="a/b", merged=[ROW])])


def at(days):
    return datetime.fromisoformat(MERGED) + timedelta(days=days)


class SurvivalTests(TestCase):
    def test_immature_merges_cost_no_requests(self):
        with patch("delivery.survival.gh_json") as github:
            result = report(AUDIT, at(29))
        github.assert_not_called()
        self.assertEqual(result["counts"][30], {"immature": 1})

    def test_uses_historical_base_and_includes_renamed_paths(self):
        detail = dict(merged_at=MERGED, merge_commit_sha=SHA, base={"ref": "release/v1"}, changed_files=1)
        tip = [{"sha": "b" * 40}]
        with patch("delivery.survival.gh_json", side_effect=[
            detail, [{"filename": "impl.py"}],
            tip, dict(status="ahead", files=[{"filename": "other"}]),
            tip, dict(status="ahead", files=[{"filename": "new", "previous_filename": "impl.py"}]),
        ]) as github:
            result = report(AUDIT, at(60))
        self.assertEqual([r["status"] for r in result["rows"]], ["unchanged", "touched", "immature"])
        self.assertIn("until=2026-01-31T00:00:00Z", github.call_args_list[2].args)
        self.assertIn("sha=release/v1", github.call_args_list[2].args)

    def test_missing_or_ambiguous_evidence_is_unknown(self):
        detail = dict(merged_at=MERGED, merge_commit_sha=SHA, base={"ref": "main"}, changed_files=1)
        files = [{"filename": "impl.py"}]
        tip = [{"sha": "b" * 40}]
        for replies in ([OSError()], [dict(detail, merge_commit_sha="wrong")], [detail, files * 2],
                        [detail, files, []], [detail, files, tip, dict(status="diverged", files=[])],
                        [detail, files, tip, dict(status="ahead", files=files * 300)]):
            with patch("delivery.survival.gh_json", side_effect=replies):
                result = report(AUDIT, at(30))
            self.assertEqual(result["counts"][30], {"unknown": 1})
