"""Five synthetic ETFs and a reserve, with a tie and a known quarterly switch."""
from decimal import Decimal as D
from fractions import Fraction as F
from unittest import TestCase

from quantlab import rotation_report, rotation_rules, strategy_walk


class BroadRotationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = dict(schema=1, symbols=["AGG", "EFA", "GLD", "SPY", "TLT"],
                        equities=["EFA", "SPY"], frequency="quarterly", lookback=252,
                        top_n=3, equity_cap_pct=70, fee_bp=5)
        cls.days = strategy_walk.sessions()
        cls.panel = {}
        for symbol in cls.spec["symbols"] + ["BIL"]:
            rows = cls.panel[symbol] = []
            for day in cls.days:
                price = 100
                if day >= "2017-03-31":
                    price = {"EFA": 200, "SPY": 150, "TLT": 125}.get(symbol, 100)
                # Even a quadrupling at the fill cannot alter the April selection.
                if symbol == "AGG" and day >= "2017-04-03":
                    price = 400
                rows.append(dict(date=day, close=str(price), total_index=str(D(price)/100),
                                 cash="0" if rows else None, split="1" if rows else None,
                                 total_return=str(D(price)/prior-1) if rows else None))
                prior = price

    def test_calendar_tie_and_equity_budget(self):
        # First observed trading session of each calendar quarter, independent
        # of the production schedule.
        first = {}
        for day in self.days:
            if day >= "2017":
                first.setdefault((day[:4], (int(day[5:7])-1)//3), day)
        self.assertEqual(len(first), 36)
        for cap in (70, 50):
            plans = rotation_rules.build(self.panel, dict(self.spec, equity_cap_pct=cap))
            self.assertEqual(list(plans["strategy"]), list(first.values()))
            self.assertEqual(list(plans["monthly"]), list(first.values()))
            self.assertEqual(list(plans["benchmark"]), ["2017-01-03"])
            for day, selected in (("2017-01-03", {"AGG", "EFA", "GLD"}),
                                  ("2017-04-03", {"EFA", "SPY", "TLT"})):
                actual = plans["strategy"][day]
                eq = selected.intersection(self.spec["equities"])
                equity_share = min(F(1, 3), F(cap, 100 * len(eq)))
                expected = {s: equity_share if s in eq else F(1, 3) if s in selected else F(0)
                            for s in self.spec["symbols"]}
                expected["BIL"] = 1 - sum(expected.values())
                self.assertEqual(sum(map(F, actual.values())), 1)
                for s, target in expected.items():
                    self.assertLessEqual(abs(F(actual[s]) - target), F(1, 10**23))

    def test_fee_sensitivity_and_missing_input(self):
        def compare(fee, panel):
            policy = dict(schema=3, spec=dict(self.spec, fee_bp=fee),
                          entry="2017-01-03", through="2025-12-31")
            return rotation_report.evaluate(policy, panel, [])

        incomplete = dict(self.panel)
        del incomplete["GLD"]
        with self.assertRaises(ValueError):
            compare(5, incomplete)
        low, high = (compare(fee, self.panel) for fee in (5, 15))
        self.assertEqual(low["orders"], high["orders"])
        for label in ("strategy", "benchmark", "monthly"):
            a, b = (result["accounts"][label]["summary"] for result in (low, high))
            self.assertGreater(D(b["cost_usd"]), D(a["cost_usd"]))
            self.assertGreater(D(a["ending_wealth_usd"]), D(b["ending_wealth_usd"]))
