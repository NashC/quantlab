"""Offline checks for the daily coverage contract."""
import json
import unittest

import collect
import universe


class UniverseTests(unittest.TestCase):
    def test_weekly_pair_first_then_eight_price_only_funds(self):
        extras = ("QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "VNQ")
        self.assertEqual(collect.SYMBOLS, ("SPY", "BIL"))
        self.assertEqual(universe.SYMBOLS, ("SPY", "BIL") + extras)
        self.assertEqual(universe.PLAN, (
            ("SPY", "eod"), ("SPY", "div"), ("SPY", "splits"),
            ("BIL", "eod"), ("BIL", "div"), ("BIL", "splits"),
        ) + tuple((symbol, "eod") for symbol in extras))
        self.assertEqual(len(set(universe.PLAN)), 14)

    def test_budget_and_report_match_requests(self):
        plan = json.loads(json.dumps(universe.describe()))
        self.assertEqual(plan["planned_calls"], len(universe.PLAN))
        self.assertEqual(plan["local_daily_limit"], collect.DAILY_LIMIT)
        self.assertEqual(plan["headroom_before_other_usage"], 4)
        self.assertEqual(plan["minimum_spacing_seconds"], collect.SPACING.total_seconds())
        self.assertEqual(
            [(symbol + ".US", kind) for symbol, kind in universe.PLAN],
            [(ticker, kind) for ticker, kinds in plan["coverage"].items() for kind in kinds],
        )


if __name__ == "__main__":
    unittest.main()
