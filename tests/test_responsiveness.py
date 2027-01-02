from unittest import TestCase
from delivery.responsiveness import signals


class ResponseTests(TestCase):
    def setUp(self):
        self.now = "2026-12-30T12:00:00Z"
        self.rows = [dict(repository="org/r", url=f"https://github.com/org/r/pull/{i}", head="abc",
                          created_at="2026-12-26T01:00:00Z", state="OPEN") for i in range(2)]
        self.queue = dict(observed_at=self.now, pull_requests=self.rows)
        self.paths = dict(queue_observed_at=self.now, pull_requests=[
            dict(row, evidence_current=True, feedback=[dict(participant="bot")]) for row in self.rows])

    def test_two_aged_unanswered_and_release(self):
        def result():
            return signals(self.queue, self.paths, {}, {})["org/r"]
        self.assertEqual(result()["unanswered"], 2)
        self.paths["pull_requests"][0]["feedback"] = [dict(participant="maintainer", at="2026-12-27T01:00:00Z")]
        self.assertEqual(result()["unanswered"], 1)
        self.assertEqual(result()["response_percent"], 50)
        self.paths["pull_requests"][1]["head"] = "old"
        self.assertEqual(result()["unanswered"], 0)
        self.paths["errors"] = ["partial"]
        self.assertIsNone(result()["response_percent"])

    def test_rejection(self):
        for row in self.rows:
            row.update(created_at="2026-12-30T11:30:00Z", state="CLOSED")
        url = self.rows[0]["url"]
        result = signals(self.queue, {}, {}, {}, {url: "Duplicate. Search linked issues first."})
        self.assertEqual(result["org/r"]["lessons"], ["Duplicate. Search linked issues first."])
        self.assertEqual(result["org/r"]["needs_review"], [self.rows[1]["url"]])

    def test_verified_fast_merge_and_late_reply(self):
        self.rows[0].update(state="MERGED", merged_at="2026-12-26T01:20:00Z", merged_by="owner", merge_commit="a"*40)
        self.paths["pull_requests"][1]["feedback"] = [dict(participant="maintainer", at=self.now)]
        result = signals(self.queue, self.paths, {}, {}, author="contributor")["org/r"]
        self.assertEqual((result["sampled"], result["response_percent"], result["unanswered"]), (2, 50, 0))
        self.rows[0]["merged_by"] = "contributor"
        self.assertEqual(signals(self.queue, self.paths, {}, {}, author="contributor")["org/r"]["sampled"], 1)

    def test_early_response_survives_late_merge_and_history_eviction(self):
        from delivery.responsiveness import response_history
        row, other = self.rows
        other.update(state="MERGED", merged_at="2026-12-27T01:00:00Z", merged_by="owner", merge_commit="b"*40)
        review = dict(pr=row["url"], participant="maintainer", url=row["url"]+"#review",
                      at="2026-12-28T08:33:00Z")
        self.paths["recent_feedback"] = [review]
        row.update(state="MERGED", merged_at="2026-12-29T06:03:00Z", merged_by="owner", merge_commit="a"*40)
        def result():
            return signals(self.queue, self.paths, {}, {}, author="author")["org/r"]
        self.assertEqual((result()["sampled"], result()["response_percent"]), (2, 100))
        self.paths["responses"] = response_history(self.queue, self.paths)
        self.paths["recent_feedback"] = []
        self.paths["pull_requests"] = []
        self.assertEqual(result()["sampled"], 2)
        self.paths["responses"] = {}
        self.assertEqual((result()["sampled"], result()["unknown"]), (1, 1))

    def test_complete_window_and_original_time(self):
        from delivery.responsiveness import response_history
        path = self.paths["pull_requests"][0]
        path["feedback"] = [dict(participant="maintainer", at=self.now,
                                 sent_at="2026-12-29T01:00:00Z", url=path["url"]+"#comment")]
        self.paths["responses"] = response_history(self.queue, self.paths)
        for row in self.rows:
            row.update(state="MERGED", merged_at=self.now, merged_by="owner", merge_commit="a"*40)
        self.paths["pull_requests"] = []
        facts = signals(self.queue, self.paths, {}, {}, author="author")["org/r"]
        self.assertEqual((facts["sampled"], facts["response_percent"]), (2, 50))

    def test_partial_first_refresh_preserves_verified_legacy_response(self):
        from delivery.responsiveness import response_history
        row = self.rows[0]
        row["state"] = "MERGED"
        review = dict(pr=row["url"], url=row["url"]+"#review", participant="maintainer",
                      at="2026-12-28T08:33:00Z")
        legacy = dict(self.paths, recent_feedback=[review])
        partial = dict(self.paths, errors=["unavailable"])
        partial["responses"] = response_history(self.queue, partial, legacy)
        recovered = response_history(self.queue, self.paths, partial)
        self.assertEqual(recovered[row["url"]], dict(first=review["at"], source=review["url"]))
