"""P26 chronological allocation choices from synthetic P25 accounts."""

from copy import deepcopy
from decimal import localcontext
import unittest

from quantlab import allocation_tradeoffs, annual_selection, strategy_walk


class AnnualSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = strategy_walk.sessions()
        cls.active = [d for d in cls.days if d >= "2017-01-01"]

    def setUp(self):
        self.grid = list(range(0, 81, 10))
        self.paths = {k: [dict(date=d, wealth_usd="10000") for d in self.active]
                      for k in ("baseline", "passive", "ewma", *(f"fixed_{p}" for p in self.grid))}

    def choose(self):
        analysis = allocation_tradeoffs.evaluate(self.paths)
        decisions = annual_selection.select(analysis, self.days)
        annual_selection.verify(decisions, self.paths)
        return decisions

    def test_entry_loss_ties_and_all_failed_are_distinct_from_eligible_zero(self):
        for p in self.grid:
            self.paths[f"fixed_{p}"][0]["wealth_usd"] = "9999"
        first = self.choose()[0]
        self.assertEqual(first, dict(year=2020, start="2017-01-03", through="2019-12-31",
                                     fill_date="2020-01-02", eligible_percent=[], weight_percent=0, fallback=True))
        self.paths["fixed_0"][0]["wealth_usd"] = "10000"
        only_zero = self.choose()[0]
        self.assertEqual(only_zero, dict(first, eligible_percent=[0], fallback=False))
        self.paths["ewma"][0]["wealth_usd"] = "9999"
        self.assertEqual(self.choose()[0], dict(first, eligible_percent=self.grid, weight_percent=80, fallback=False))

    def test_preceding_close_and_carry_forward(self):
        # The first mark of 2018 is flat relative to initial cash, down 20% from the preceding close.
        self.paths["fixed_80"][self.active.index("2017-12-29")]["wealth_usd"] = "12500"
        self.paths["fixed_60"][self.active.index("2018-01-02")]["wealth_usd"] = "8000"
        decisions = self.choose()
        self.assertEqual([d["weight_percent"] for d in decisions], [70, 70, 80, 80, 80, 80])
        self.assertEqual(decisions[1]["eligible_percent"], [0, 10, 20, 30, 40, 50, 70])
        self.assertEqual(decisions[1]["start"], "2018-01-02")
        self.assertEqual(decisions[1]["fill_date"], "2021-01-04")

    def test_first_fill_and_later_wealth_cannot_affect_current_choice(self):
        before = self.choose()
        self.paths["fixed_80"][self.active.index("2020-01-02")]["wealth_usd"] = "2000"
        after = self.choose()
        self.assertEqual(after[0], before[0])
        self.assertEqual([d["weight_percent"] for d in after], [80, 70, 70, 70, 80, 80])
        self.paths["fixed_70"][-1]["wealth_usd"] = "1"
        self.assertEqual(self.choose(), after)

    def test_only_drawdown_enters_and_tolerance_is_inclusive(self):
        analysis = allocation_tradeoffs.evaluate(self.paths)
        first = analysis["windows"][0]
        first["fixed_no_worse"] = []
        for pair in first["pairs"].values():
            pair["relative_growth"] = "1000"
            pair["outcome"] = "ewma"
        first["pairs"]["fixed_80"]["drawdown_relief"] = "1.01E-40"
        first["pairs"]["fixed_70"]["drawdown_relief"] = "1E-40"
        first["pairs"]["fixed_60"]["drawdown_relief"] = "-0.1"
        analysis["windows"][-1] = None
        with localcontext(prec=3):
            decision = annual_selection.select(analysis, self.days)[0]
        self.assertEqual(decision["eligible_percent"], self.grid[:-1])
        self.assertEqual(decision["weight_percent"], 70)

    def test_misaligned_training_dates_and_invalid_gaps_fail(self):
        analysis = allocation_tradeoffs.evaluate(self.paths)
        with self.assertRaisesRegex(ValueError, "calendar"):
            annual_selection.select(analysis, self.days[1:])
        window = analysis["windows"][12]
        window["through"] = "2021-01-04"
        with self.assertRaisesRegex(ValueError, "training interval"):
            annual_selection.select(analysis, self.days)
        window["through"] = "2020-12-31"
        for value in ("NaN", "-Infinity", "oops", "-2", None):
            window["pairs"]["fixed_0"]["drawdown_relief"] = value
            with self.assertRaisesRegex(ValueError, "drawdown comparison"):
                annual_selection.select(analysis, self.days)

    def test_reject_forged_decisions_and_shifted_marks(self):
        choices = self.choose()
        for key, value in (("year", 2021), ("weight_percent", 70), ("eligible_percent", [80]),
                           ("fill_date", "2020-01-03"), ("fallback", 0), ("through", "2020-01-02")):
            bad = deepcopy(choices)
            bad[0][key] = value
            with self.assertRaisesRegex(ValueError, "daily marks"):
                annual_selection.verify(bad, self.paths)
        self.paths["fixed_10"][2]["wealth_usd"] = "9000"
        with self.assertRaisesRegex(ValueError, "daily marks"):
            annual_selection.verify(choices, self.paths)
        self.paths["fixed_10"][2]["date"] = self.active[3]
        with self.assertRaisesRegex(ValueError, "calendar"):
            annual_selection.verify(choices, self.paths)
