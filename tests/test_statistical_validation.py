import unittest
from decimal import Decimal
from datetime import date, timedelta

import numpy as np

from quantlab.codec import json_bytes
from quantlab.statistical_validation import _means, holm, validate_grid


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.days = [str(date(2010, 1, 1) + timedelta(days=i)) for i in range(103)]
        self.base = dict.fromkeys(self.days, 0.)
        self.grid = {p: {d: p * (.01 + .001 * (i % 5)) for i, d in enumerate(self.days)} for p in (-1, 1)}

    def run_grid(self, **kwargs):
        return validate_grid(self.days, self.base, self.grid, draws=999, block=5, **kwargs)

    def test_holm_stepdown_monotonicity_and_cap(self):
        np.testing.assert_allclose(holm([.03, .01, .011, .9]), [.06, .04, .04, .9])
        self.assertEqual(holm([.6, .6]), [1, 1])
        for p in ([], [-.1], [np.nan], [2]):
            with self.assertRaises(ValueError):
                holm(p)

    def test_direct_circular_resampling_keeps_pairs_and_tail(self):
        x = np.arange(206).reshape(103, 2) * .0001
        for block in (1, 5):
            rng = np.random.default_rng(13)
            direct = []
            for _ in range(78):
                starts = rng.integers(len(x), size=(len(x) + block - 1) // block)
                days = [(s + offset) % len(x) for s in starts for offset in range(block)]
                direct.append(x[days[:len(x)]].mean(axis=0))
            np.testing.assert_allclose(_means(x, 78, block, 13), direct, atol=1e-15)

    def test_negative_positive_replay_and_order(self):
        report = self.run_grid()
        first, second = report["trials"]
        self.assertEqual(first["p_holm"], 1)
        self.assertEqual(second["p_holm"], .002)
        self.assertTrue(second["sign_reversal"])
        self.assertAlmostEqual(second["change_from_previous"], 2 * second["mean_daily_excess"])
        np.testing.assert_allclose(first["basic_ci"], [-v for v in reversed(second["basic_ci"])])
        self.grid = dict(reversed(self.grid.items()))
        self.assertEqual(json_bytes(report), json_bytes(self.run_grid()))
        self.assertNotEqual(report["trials"], self.run_grid(seed=8)["trials"])

    def test_constant_and_zero_trials_remain_in_family(self):
        self.grid.update({2: self.base, 3: dict.fromkeys(self.days, .01)})
        report = self.run_grid()
        self.assertEqual(report["trials"][1]["p_holm"], .004)
        for trial in report["trials"][2:]:
            self.assertIsNone(trial["basic_ci"])
            self.assertIsNone(trial["p_holm"])
            self.assertFalse(trial["reject_nonpositive"])

    def test_simultaneous_radius_matches_direct_paired_block_draws(self):
        report = self.run_grid(seed=91)
        rng = np.random.default_rng(91)
        levels = np.array([list(path.values()) for path in self.grid.values()]).T
        starts = rng.integers(103, size=(999, 21))
        index = ((starts[:, :, None] + np.arange(5)) % 103).reshape(999, -1)[:, :103]
        direct = (levels[index].mean(axis=1) - levels.mean(axis=0))
        expected = sorted(np.abs(direct).max(axis=1))[949]
        self.assertAlmostEqual(report["simultaneous_radius"], expected)
        for row in report["trials"]:
            lo, hi = row["simultaneous_ci"]
            self.assertAlmostEqual((hi - lo) / 2, expected)
            self.assertAlmostEqual((hi + lo) / 2, row["mean_daily_excess"])

    def test_decimal_ledgers_constant_grid_and_insufficient_resolution(self):
        self.grid = {i: dict.fromkeys(self.days, Decimal("0.01")) for i in range(60)}
        report = self.run_grid()
        self.assertIsNone(report["simultaneous_radius"])
        self.assertFalse(report["holm_resolution_sufficient"])
        self.assertEqual(report["estimated_trials"], 0)
        self.grid[0][self.days[-1]] = Decimal("sNaN")
        with self.assertRaises(ValueError):
            self.run_grid()

    def test_invalid_returns_dates_and_config(self):
        for value in (float("nan"), -1.1, True, "0"):
            self.grid[1][self.days[0]] = value
            with self.assertRaises(ValueError):
                self.run_grid()
        self.grid[1].pop(self.days[0])
        with self.assertRaisesRegex(ValueError, "session grid"):
            self.run_grid()
        self.days.reverse()
        with self.assertRaises(ValueError):
            self.run_grid()
