"""P33 paired draws, original P32 identity and independent path checks."""

from decimal import Decimal as D
from random import Random
import unittest

import numpy as np

from quantlab import downside_sample, history_accounts, tail_sampling


class TailSamplingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n = len(history_accounts.sessions()) - 1
        cls.path = [D("-.001")] + [D("-.03") if i % 61 == 0 else D(".0006") for i in range(cls.n)]

    def test_exact_p32_order_and_shared_draws(self):
        actual = tail_sampling.simulate({"a": self.path, "b": self.path.copy()}, 126)
        logs = np.log1p(np.asarray(self.path, dtype=float))
        old = np.concatenate([downside_sample._losses(logs, indices)
                              for indices in downside_sample._batches(self.n)])
        np.testing.assert_array_equal(actual["a"], np.round(old, 12))
        np.testing.assert_array_equal(actual["b"], actual["a"])

    def test_first_and_last_draw_by_direct_compounding(self):
        for block in (63, 252):
            draws = tail_sampling.simulate({"a": self.path, "entry": [D("-.2")] + [D(0)] * self.n}, block)
            self.assertEqual(draws["a"].shape, (2000,))
            np.testing.assert_array_equal(draws["entry"], .2)
            rng = Random(3201)
            for i in range(2000):
                starts = [rng.randrange(self.n) for _ in range(0, self.n, block)]
                if i not in (0, 1999):
                    continue
                balance, peak, loss = .999, 1., .001
                for j in range(self.n):
                    k = (starts[j // block] + j % block) % self.n
                    balance *= 1 + float(self.path[k+1])
                    peak = max(peak, balance)
                    loss = max(loss, 1 - balance / peak)
                self.assertAlmostEqual(draws["a"][i], loss, places=11)

    def test_reject_invalid_input(self):
        for block in (0, 125, 126., True):
            with self.assertRaises(ValueError):
                tail_sampling.simulate({"a": self.path}, block)
        for path in (self.path[:-1], [D(".1"), *self.path[1:]], [*self.path[:-1], D("NaN")],
                     [*self.path[:-1], D("-1")], [*self.path[:-1], 0]):
            with self.assertRaises(ValueError):
                tail_sampling.simulate({"a": path}, 126)
