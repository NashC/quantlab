"""Independent checks of signal-time exposure limits."""
from unittest import TestCase

import numpy as np

from quantlab.etf_limits import constrain


class LimitTests(TestCase):
    def setUp(self):
        self.history = np.random.default_rng(17).normal(0, .01, (252, 4))
        self.weights = np.array([.2, .1, .4, .3])
        self.labels = [dict(asset=a, flagged=f) for a, f in
                       [("Equity", True), ("Equity", False), ("Unknown", True), ("Unknown", False)]]
        self.controls = dict(asset_cap=100, flagged_cap=100, correlation=0)

    def run_limits(self, **updates):
        return constrain(self.history, self.weights, self.labels, dict(self.controls, **updates))

    def test_reductions_leave_cash_and_include_unknowns(self):
        np.testing.assert_array_equal(self.run_limits(), self.weights)
        # Flagged positions halve. The unknown bucket then falls from 50% to 25%.
        np.testing.assert_allclose(self.run_limits(flagged_cap=30, asset_cap=25), [.1,.1,.1,.15])
        np.testing.assert_array_equal(self.weights, [.2,.1,.4,.3])

    def test_last_63_positive_only_constants_and_order(self):
        x = self.history[-63:, 0]
        self.history[-63:, 1] = -x
        self.history[-63:, 2] = x * 3
        self.history[-63:, 3] = .03
        before = self.history.copy()
        np.testing.assert_array_equal(self.run_limits(correlation=90), [.2,.1,0,0])
        np.testing.assert_array_equal(self.history, before)
        np.testing.assert_array_equal(self.run_limits(), self.weights)

    def test_exclusions_do_not_block_later_picks(self):
        self.history[:, 1] = self.history[:, 0]
        np.testing.assert_array_equal(self.run_limits(flagged_cap=0, correlation=90), [0,.1,0,.3])

    def test_only_kept_picks_block_later_picks(self):
        u, v = np.linalg.qr(self.history[-63:, :2]-self.history[-63:, :2].mean(axis=0))[0].T
        self.history[-63:] = np.column_stack([u, .8*u+.6*v, v, .6*v+.8*u])
        np.testing.assert_array_equal(self.run_limits(correlation=55), [.2,0,.4,0])
        np.testing.assert_array_equal(self.run_limits(correlation=80), [.2,.1,.4,0])

    def test_invalid_controls(self):
        for overrides in (dict(asset_cap=0), dict(correlation=49), dict(correlation=100),
                          dict(flagged_cap=-1), dict(flagged_cap=True), dict(asset_cap=20.)):
            with self.assertRaises(ValueError):
                self.run_limits(**overrides)

    def test_empty_selection(self):
        self.assertEqual(len(constrain(self.history[:, :0], self.weights[:0], [], self.controls)), 0)
