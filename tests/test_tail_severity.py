from decimal import Decimal as D, localcontext
import unittest

import numpy as np

from quantlab import downside_sample, history_accounts
from quantlab.tail_severity import summarize


class TailSeverityTests(unittest.TestCase):
    def test_inclusive_ties_and_fixed_tail_count(self):
        values = np.repeat([.2, .3, .5], [1000, 950, 50])
        original = values.copy()
        with localcontext(prec=3):
            result = summarize(values)
        np.testing.assert_array_equal(original, values)
        self.assertEqual(result["median"], "0.250000000000")
        self.assertEqual(result["p95"], "0.300000000000")
        self.assertEqual(D(result["tail_mean"]), D(".4"))
        self.assertEqual(result["freq30"], "0.5")
        self.assertEqual(result["frequencies"], {"10":"1", "20":"1", "30":"0.5", "40":"0.025"})
        self.assertAlmostEqual(float(result["mc_se"]), (.25 / 2000)**.5, places=12)

    def test_p32_equivalence(self):
        days = history_accounts.sessions()
        path = [D("-.30")] + [D(0)] * (len(days)-1)
        expected = downside_sample.evaluate({"a": path}, days)["a"]
        result = summarize(np.full(2000, .30))
        self.assertEqual({k: result[k] for k in expected}, expected)
        self.assertEqual(D(result["mc_se"]), 0)
        self.assertEqual(D(summarize(np.zeros(2000))["mc_se"]), 0)

    def test_invalid_samples(self):
        for values in (np.ones(1999), np.ones((2000, 1)), np.ones(2000, dtype=bool),
                       *[np.full(2000, x) for x in (-.1, 1.01, np.inf, np.nan)]):
            with self.assertRaises(ValueError):
                summarize(values)
