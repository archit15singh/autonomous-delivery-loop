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

    def test_pacing_and_rejection(self):
        from delivery.responsiveness import next_opening
        for row in self.rows:
            row.update(created_at="2026-12-30T11:30:00Z", state="CLOSED")
        self.assertEqual(next_opening(self.queue), "2026-12-30T12:30:00+00:00")
        self.queue["observed_at"] = "2026-12-30T12:30:00Z"
        self.assertIsNone(next_opening(self.queue))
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
