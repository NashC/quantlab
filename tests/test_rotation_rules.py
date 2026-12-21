from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_rules as rules, strategy_walk


class RotationTests(TestCase):
    def setUp(self):
        self.spec = dict(schema=1, symbols=["EFA", "GLD", "QQQ", "SPY"], equities=["EFA", "QQQ", "SPY"],
                         frequency="quarterly", lookback=252, top_n=3, equity_cap_pct=70, fee_bp=5)
        self.days = strategy_walk.sessions()
        self.panel = {s: [dict(date=d, total_index="1") for d in self.days] for s in [*self.spec["symbols"], "BIL"]}

    def test_tie_calendar_and_cap(self):
        result = rules.build(self.panel, self.spec)
        self.assertEqual(len(result["strategy"]), 36)
        self.assertEqual(list(result["strategy"])[:2], ["2017-01-03", "2017-04-03"])
        self.assertEqual(result["strategy"].keys(), result["monthly"].keys())
        self.assertEqual(list(result["benchmark"]), ["2017-01-03"])
        self.assertEqual(result["benchmark"]["2017-01-03"]["BIL"], D(".05"))
        for weights in result["strategy"].values():
            self.assertEqual(weights["SPY"], 0)
            self.assertEqual(weights["BIL"], 0)
            self.assertEqual(sum(weights.values()), 1)
        capped = rules.build(self.panel, dict(self.spec, equity_cap_pct=40))["strategy"]["2017-01-03"]
        self.assertEqual(capped["EFA"], D(".2"))
        self.assertEqual(capped["QQQ"], D(".2"))
        self.assertEqual(capped["GLD"], result["strategy"]["2017-01-03"]["GLD"])
        self.assertEqual(sum(capped.values()), 1)

    def test_window_ends_before_fill(self):
        for n in (63, 126, 252):
            i = self.days.index("2017-01-03")
            rows = self.panel["SPY"]
            rows[i-1-n]["total_index"] = "0.5"
            rows[i]["total_index"] = "0.1"
            schedule = rules.build(self.panel, dict(self.spec, top_n=1, lookback=n, frequency="monthly"))["strategy"]
            self.assertEqual(len(schedule), 108)
            self.assertEqual(schedule["2017-01-03"]["SPY"], D(".7"))
            self.assertEqual(schedule["2017-01-03"]["BIL"], D(".3"))
            rows[i-1-n]["total_index"] = "1"

    def test_invalid_settings_and_calendar(self):
        for key, value in (("fee_bp", True), ("top_n", 5), ("symbols", ["BIL", "GLD"]),
                           ("equities", ["AAA"]), ("equities", ["SPY", "EFA"]), ("equity_cap_pct", -1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rules.validate(dict(self.spec, **{key:value}))
        self.panel["GLD"].pop()
        with self.assertRaisesRegex(ValueError, "calendar"):
            rules.build(self.panel, self.spec)
