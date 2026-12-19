"""P32.1 synthetic paired draws and compounding checks."""

from decimal import Decimal as D, localcontext
from random import Random
import unittest

import numpy as np

from quantlab import downside_sample as sample, history_accounts


class DownsideSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        cls.zero = [D(0)] * len(cls.days)

    def test_entry_once_inclusive_thresholds_and_shared_samples(self):
        paths = {str(t): [-D(t)/100, *self.zero[1:]] for t in (0, 10, 20, 30, 40)}
        paths["shock"] = self.zero.copy()
        paths["shock"][4] = D("-.25")
        paths["copy"] = paths["shock"].copy()
        with localcontext(prec=3):
            report = sample.evaluate(paths, self.days)
        for t in (0, 10, 20, 30, 40):
            item = report[str(t)]
            for key in ("median", "p95"):
                self.assertEqual(D(item[key]), D(t)/100)
            self.assertEqual(item["frequencies"], {str(v): str(int(v <= t)) for v in (10, 20, 30, 40)})
        self.assertEqual(report["shock"], report["copy"])
        p = D(report["shock"]["frequencies"]["20"])
        self.assertTrue(0 < p < 1)
        self.assertEqual(sample.evaluate({"shock": paths["shock"]}, self.days)["shock"], report["shock"])

    def test_wrapping_and_truncation(self):
        n = len(self.days)-1
        rng = Random(3201)
        count = 0
        for indices in sample._batches(n):
            self.assertEqual(indices.shape[1], n)
            for row in indices:
                starts = [rng.randrange(n) for _ in range(36)]
                self.assertEqual(row[::126].tolist(), starts)
                self.assertEqual(row[-1], (starts[-1]+n-35*126-1) % n)
            count += len(indices)
        self.assertEqual(count, 2000)

    def test_peaks_persist_across_blocks(self):
        # Double, decline 10% on the last day of block one and 20% on
        # the first day of block two. Recover before the end.
        values = np.log1p(np.array([-.05, 1, -.1, -.2, .5, 0]))
        indices = np.array([[0] + [4]*124 + [1, 2, 3]])
        self.assertAlmostEqual(sample._losses(values, indices)[0], .28)

    def test_reject_bad_paths(self):
        for rows in (self.zero[1:], [D(".1"), *self.zero[1:]], [*self.zero[:-1], D("NaN")],
                     [*self.zero[:-1], D(-1)], [*self.zero[:-1], 0.1]):
            with self.assertRaises(ValueError):
                sample.evaluate({"bad": rows}, self.days)
        with self.assertRaises(ValueError):
            sample.evaluate({"a": self.zero}, self.days[:-1])
