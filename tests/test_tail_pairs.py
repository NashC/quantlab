from decimal import Decimal as D, localcontext
import unittest

import numpy as np

from quantlab.tail_pairs import compare


class PairedDrawdowns(unittest.TestCase):
    def test_linear_quantiles_and_signed_relief(self):
        strategy = np.full(2000, .5)
        control = np.repeat([.1, .4, .5, .8], [100, 900, 900, 100])
        with localcontext(prec=3):
            result = compare(strategy, control)
        self.assertTrue(all(isinstance(v, str) for v in result.values()))
        self.assertEqual({k: D(v) for k, v in result.items()},
                         dict(win=D(".05"), tie=D(".45"), p05=D("-.115"),
                              median=D("-.05"), p95=D(".015"), tail_mean=D(".3")))

    def test_tail_cutoff_ties_are_fractional_and_order_independent(self):
        control = np.repeat([.9, .7, .1], [50, 200, 1750])
        strategy = np.repeat([.6, .9, .5, .8], [50, 100, 100, 1750])
        result = compare(strategy, control)
        self.assertEqual(D(result["tail_mean"]), D(".15"))
        self.assertEqual(result, compare(strategy[::-1], control[::-1]))

    def test_pairing_matters_even_with_identical_marginals(self):
        a = np.repeat([.2, .4], 1000)
        self.assertEqual(D(compare(a, a)["tie"]), 1)
        result = compare(a[::-1], a)
        self.assertEqual(D(result["win"]), D(".5"))
        self.assertEqual(D(result["tail_mean"]), D(".2"))

    def test_invalid_draws(self):
        good = np.zeros(2000)
        for bad in (good[:-1], good[:, None], good.tolist(), good.astype(bool), good.astype(complex),
                    *(np.full(2000, v) for v in (-.1, 1.01, np.inf, np.nan))):
            with self.assertRaises(ValueError):
                compare(good, bad)
            with self.assertRaises(ValueError):
                compare(bad, good)
