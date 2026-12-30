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
