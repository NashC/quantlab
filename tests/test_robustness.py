"""Hand-computed path comparisons and endpoint checks."""

import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal as D, localcontext

from quantlab.calendar import xnys
from quantlab.portfolio import simulate_portfolio
from quantlab.robustness import HORIZONS, robustness
from test_portfolio import _prices


class RobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.portfolio = simulate_portfolio(_prices([(100, 100), (90, 110)]), {"A": D(1)})
        first, last = date(2016, 1, 4), date(2022, 1, 3)
        cls.days = [x.date() for x in xnys(first, last).sessions_in_range(first, last)]

    def path(self, levels):
        rows = tuple(replace(self.portfolio.ledger[0], session=day, wealth_after_fees_usd=D(value))
                     for day, value in zip(self.days, levels))
        return replace(self.portfolio, starting_cash_usd=D(100), ledger=rows)

    def test_daily_capture_excludes_entry_and_flat_dates(self):
        # Both have entry fees and the last 80/20 change is flat.
        sample = robustness({"passive": self.path([80, 100, 80, 80]),
                             "candidate": self.path([80, 90, 99, 120])})
        self.assertEqual([sample[k] for k in ("up_intervals", "down_intervals", "flat_intervals")], [1, 1, 1])
        self.assertEqual(sample["portfolios"]["candidate"]["capture"], {"up": D(".5"), "down": D("-.5")})
        flat = robustness({"passive": self.path([100, 100])})["portfolios"]["passive"]
        self.assertEqual(flat["capture"], {"up": None, "down": None})
        self.assertIsNone(flat["underwater"]["longest"])

    def test_recovery_at_equal_peak_and_censored_longer_spell(self):
        p = self.path([90, 80, 100, 100, 98, 95, 95, 99])
        info = robustness({"passive": p})["portfolios"]["passive"]["underwater"]
        self.assertEqual(info["recovered"], 1)
        self.assertEqual(info["closes_below"], 6)
        self.assertEqual(info["fraction_below"], D(".75"))
        self.assertEqual(info["longest"], info["current"])
        spell = info["current"]
        self.assertEqual(spell["peak"], self.days[3])
        self.assertEqual(spell["trough"], self.days[5])
        self.assertIsNone(spell["recovery"])
        self.assertEqual(spell["elapsed_days"], 6)
        self.assertEqual(spell["days_from_trough"], 2)
        early = robustness({"passive": self.path([99, 90, 100])})["portfolios"]["passive"]["underwater"]
        self.assertEqual(early["longest"]["peak"], "initial_cash")
        self.assertEqual(early["longest"]["recovery"], self.days[2])
        self.assertEqual(early["longest"]["closes_below"], 2)
        self.assertIsNone(early["current"])

    def test_all_windows_require_both_endpoints_and_ties_never_win(self):
        for n in HORIZONS:
            with self.subTest(n=n), localcontext(prec=6):
                flat = [100] * n
                data = robustness({"passive": self.path(flat)})["portfolios"]["passive"]
                self.assertIsNone(data["rolling"][str(n)])
                paths = dict(passive=self.path(flat + [100, 100, 100]), candidate=self.path(flat + [100, 90, 110]))
                row = robustness(paths)["portfolios"]["candidate"]["rolling"][str(n)]
                self.assertEqual((row["windows"], row["wins"], row["ties"]), (3, 1, 1))
                self.assertEqual(row["median_return"], 0)
                self.assertEqual(row["worst_return"], D("-.1"))
                self.assertEqual(row["worst_start"], self.days[1])
                self.assertEqual(row["worst_end"], self.days[n + 1])
                self.assertEqual(row["benchmark_same_window"], 0)
                self.assertAlmostEqual(float(row["win_rate"]), 1/3)

    def test_unaligned_incomplete_or_invalid_ledgers_are_rejected(self):
        base = self.path([100, 90, 105])
        with self.assertRaisesRegex(ValueError, "XNYS"):
            robustness({"passive": replace(base, ledger=base.ledger[::2])})
        with self.assertRaisesRegex(ValueError, "aligned"):
            robustness({"passive": base, "candidate": self.path([100, 101])})
        for value in (0, "NaN", "Infinity", -1):
            with self.assertRaisesRegex(ValueError, "positive"):
                robustness({"passive": self.path([100, value])})
