import unittest
from unittest.mock import patch

from delivery.upstream_cutoff import search


class LargeScopeTest(unittest.TestCase):
    @patch("delivery.upstream_cutoff.gh_json")
    def test_paginate_before_filtering_exact_repositories(self, api):
        def page(numbers):
            return dict(total_count=251, incomplete_results=False, items=[
                dict(html_url=f"https://github.com/Org/r{i}/pull/1",
                     repository_url=f"https://api.github.com/repos/Org/r{i}") for i in numbers])
        api.side_effect = [page(range(100)), page(range(100, 200)), page(range(200, 251))]
        scope = " ".join(f"repo:org/r{i}" for i in range(1, 251))
        result = search(f"is:pr author:example {scope} is:open")
        self.assertEqual(len(result), 250)
        self.assertTrue(result[-1]["html_url"].endswith("/r250/pull/1"))
        for call in api.call_args_list:
            self.assertIn("q=is:pr author:example is:open is:public", call.args)

    @patch("delivery.upstream_cutoff.gh_json")
    def test_partial_search_cannot_report_empty_scope(self, api):
        api.return_value = dict(total_count=0, incomplete_results=True, items=[])
        with self.assertRaises(ValueError):
            search("is:pr author:example " + " ".join(f"repo:org/r{i}" for i in range(100)))

    @patch("delivery.upstream_cutoff.gh_json")
    def test_split_before_scope_filter_and_check_total(self, api):
        scope = " ".join(f"repo:org/r{i}" for i in range(11))

        def page(*args):
            query = next(arg for arg in args if arg.startswith("q="))
            self.assertIn("is:public", query)
            if ".." not in query or "00:00:00Z..2027-01-01T00:00:01Z" in query:
                return dict(total_count=1001, incomplete_results=False)
            # Simulate the two children with 500 and 501 unique results.
            left = query.endswith("00:00:00Z")
            if "is:open" in query:
                left = "created:1970-" in query
            count = 500 if left else 501
            offset = (int(args[-1].split("=")[1]) - 1) * 100 if args[-1].startswith("page=") else 0
            return dict(total_count=count, incomplete_results=False, items=[
                dict(html_url=f"{left}/{i}", repository_url=f"https://api.github.com/repos/org/r{i}")
                for i in range(offset, min(offset + 100, count))])

        api.side_effect = page
        for field in ("created", "merged", "is:open"):
            term = field if field == "is:open" else field + ":2027-01-01T00:00:00Z..2027-01-01T00:00:01Z"
            self.assertEqual(len(search(f"is:pr author:example {scope} {term}")), 22)

    @patch("delivery.upstream_cutoff.gh_json")
    def test_changed_count_and_unsplittable_range_fail_closed(self, api):
        large = dict(total_count=1001, incomplete_results=False)
        empty = dict(total_count=0, incomplete_results=False, items=[])
        api.side_effect = [large, empty, empty, large]
        with self.assertRaisesRegex(ValueError, "changed"):
            search("is:pr is:open")
        with self.assertRaisesRegex(ValueError, "one second"):
            search("is:pr created:2027-01-01T00:00:00Z..2027-01-01T00:00:00Z")
