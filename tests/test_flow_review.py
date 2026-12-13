"""Synthetic observations only. Preserve the monitor's count and all original flags."""

import copy
import json
import unittest
from datetime import date
from decimal import localcontext

from quantlab.flow_review import review
from quantlab.fund_flows import parse
from test_fund_flows import workbook


class FlowReviewTests(unittest.TestCase):
    def test_jump_and_following_guard_span_holiday_without_using_extra_price(self):
        rows = parse("EEM", workbook(("Jan 11, 2024", "10", "125"),
                                     ("Jan 12, 2024", "10", "100"),
                                     ("Jan 15, 2024", "40", "75"),
                                     ("Jan 16, 2024", "10", "103"),
                                     ("Jan 17, 2024", "10", "100")))
        original = copy.deepcopy(rows)
        result = review(rows)
        self.assertEqual(rows, original)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["clusters"], [dict(first="2024-01-12", last="2024-01-16", count=2)])
        self.assertEqual(result["reasons"], {"basis_review": 1, "previous_basis_review": 1})
        self.assertEqual(result["jump_fields"], {"shares_outstanding": 1})
        guard = result["findings"][1]
        self.assertEqual(guard["previous"]["date"], "2024-01-12")
        self.assertEqual(guard["ratios"]["shares_outstanding"], "1.03")
        self.assertEqual(guard["jumps"], [])

    def test_distinguish_consecutive_jump_causes_even_at_low_ambient_precision(self):
        rows = parse("EEM", workbook(("Jan 02, 2024", "20", "100"),
                                     ("Jan 03, 2024", "25", "124"),
                                     ("Jan 04, 2024", "20", "155"),
                                     ("Jan 05, 2024", "20", "156")))
        expected = review(rows)
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(review(rows), expected)
        self.assertEqual(expected["jump_fields"], {"nav_usd": 1, "nav_usd+shares_outstanding": 1})
        self.assertEqual(expected["withheld"], 3)
        self.assertEqual(len(expected["clusters"]), 1)

    def test_missing_inputs_and_absent_dates_are_separate_and_never_bridged(self):
        rows = parse("EEM", workbook(("Jan 02, 2024", "20", "100"),
                                     ("Jan 03, 2024", "20", "--"),
                                     ("Jan 04, 2024", "21", "100"),
                                     ("Jan 08, 2024", "30", "500")))
        result = review(rows)
        self.assertEqual(result["missing_sessions"], ["2024-01-05"])
        self.assertEqual(result["reasons"], {"missing_input": 1, "missing_previous": 1, "session_gap": 1})
        self.assertEqual([c["count"] for c in result["clusters"]], [2, 1])
        self.assertNotIn("shares_outstanding", result["findings"][0]["ratios"])
        self.assertIsNone(result["findings"][-1]["previous"])
        self.assertEqual(result["findings"][-1]["ratios"], {})

    def test_split_shows_endpoint_evidence_without_reclassifying_or_adjusting(self):
        for shares in ("100", "300"):
            rows = parse("EEM", workbook(("Jul 23, 2008", "60", "100"),
                                         ("Jul 24, 2008", "20", shares)))
            result = review(rows)
            self.assertEqual(result["reasons"], {"split_review": 1})
            self.assertEqual(result["jump_fields"], {})
            self.assertEqual(result["findings"][0]["current"]["shares_outstanding"], int(shares))

    def test_bounded_review_retains_the_jump_before_the_first_interval(self):
        rows = parse("EEM", workbook(("Jan 11, 2024", "10", "125"), ("Jan 12, 2024", "10", "100"),
                                     ("Jan 16, 2024", "10", "130"), ("Jan 17, 2024", "10", "131"),
                                     ("Jan 18, 2024", "10", "132"), ("Jan 19, 2024", "20", "132")))
        result = review(rows, baseline=date(2024, 1, 16), through=date(2024, 1, 18))
        self.assertEqual(result["first"], "2024-01-17")
        self.assertEqual(result["findings"][0]["trigger_date"], "2024-01-16")
        self.assertEqual(result["reasons"], {"previous_basis_review": 1})
        self.assertEqual(result["expected_sessions"], 2)
        self.assertEqual(result["estimated"], 1)
        self.assertEqual(result["clusters"], [dict(first="2024-01-17", last="2024-01-17", count=1)])

    def test_bounds_cannot_silently_shorten_or_bridge_an_interval(self):
        rows = parse("EEM", workbook(("Jan 02, 2024", "10", "100"), ("Jan 04, 2024", "10", "100"),
                                     ("Jan 08, 2024", "10", "100")))
        result = review(rows, baseline=date(2024, 1, 2), through=date(2024, 1, 5))
        self.assertEqual(result["missing_sessions"], ["2024-01-03", "2024-01-05"])
        self.assertEqual(result["reasons"], {"session_gap": 1})
        self.assertIsNone(result["findings"][0]["previous"])
        self.assertEqual(result["expected_sessions"], 3)
        for start, end in [(None, 8), (2, None), (3, 4), (2, 9), (4, 4), (2, 6), (1, 8)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                review(rows, baseline=date(2024, 1, start) if start else None,
                       through=date(2024, 1, end) if end else None)

    def test_reject_ambiguous_series(self):
        rows = parse("EEM", workbook(("Jan 02, 2024", "20", "100"),
                                     ("Jan 03, 2024", "20", "101")))
        self.assertEqual(review(rows)["withheld"], 0)
        for invalid in ([], rows[::-1], rows * 2, [rows[0], dict(rows[1], symbol="IEF")]):
            with self.assertRaises(ValueError):
                review(invalid)
