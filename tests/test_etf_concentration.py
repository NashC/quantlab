"""Independent examples of portfolio concentration at the signal date."""
import json
from unittest import TestCase

import numpy as np

from quantlab.etf_concentration import measure


class ConcentrationTests(TestCase):
    def setUp(self):
        self.r = np.random.default_rng(13).normal(0, .01, (252, 4))
        self.labels = [dict(asset=a, reviewed=i < 2, flagged=i in (1, 2))
                       for i, a in enumerate(["Equity", "Equity", "Unknown", ""])]

    def test_window_sign_cash_and_constant_exclusion(self):
        self.r[-63:, 1] = -self.r[-63:, 0]
        self.r[:, 2] = .003
        before = self.r.copy()
        result = measure(self.r, np.array([.4,.2,.2,0.]), self.labels)
        np.testing.assert_array_equal(self.r, before)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["constant_count"], 1)
        self.assertEqual(result["pair_count"], 1)
        self.assertAlmostEqual(result["max_correlation"], -1.)
        self.assertAlmostEqual(result["mean_correlation"], -1.)
        self.assertAlmostEqual(result["effective_count"], .8**2/.24)
        self.assertAlmostEqual(result["flagged_weight"], .4)
        self.assertAlmostEqual(result["unreviewed_weight"], .2)
        self.assertAlmostEqual(result["asset_weight"], .6)
        self.assertAlmostEqual(result["unknown_weight"], .2)
        self.assertEqual(result["largest_asset"], "Equity")

    def test_no_pairs(self):
        for w, name in ((0., "None"), (.7, "Unknown")):
            result = measure(self.r, np.array([0.,0.,0.,w]), self.labels)
            self.assertIsNone(result["max_correlation"])
            self.assertIsNone(result["mean_correlation"])
            self.assertEqual(result["largest_asset"], name)
            self.assertEqual(result["effective_count"], int(w > 0))

    def test_multiple_strips_match_full_correlation(self):
        n = 1163
        panel = np.random.default_rng(77).normal(0, .01, (252,n))
        result = measure(panel, np.full(n, 1/n), self.labels[:1]*n)
        pairs = np.corrcoef(panel[-63:].T)[np.tril_indices(n, -1)]
        self.assertEqual(result["pair_count"], pairs.size)
        self.assertAlmostEqual(result["mean_correlation"], pairs.mean())
        self.assertAlmostEqual(result["max_correlation"], pairs.max())
        self.assertAlmostEqual(result["effective_count"], n)

    def test_invalid_inputs(self):
        for w in ([.6,.6,0,0], [-1,1,0,0], [np.nan,0,0,0], [1]):
            with self.assertRaises(ValueError):
                measure(self.r, np.array(w), self.labels)
        with self.assertRaises(ValueError):
            measure(self.r[:-1], np.zeros(4), self.labels)
