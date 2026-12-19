"""P31.4 synthetic block, omission, pairing and family checks."""

from decimal import Decimal as D, localcontext
import unittest

from quantlab import history_accounts, resilience_stats as stats


class ResilienceStatsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        cls.benchmarks = {str(i): "base" for i in range(9)}
        cls.flat = [D(0)] * len(cls.days)
        cls.paths = dict.fromkeys([*cls.benchmarks, "base"], cls.flat)

    def test_ties_and_paired_paths(self):
        common = [D(".01") if i % 2 else D("-.02") for i in range(len(self.days))]
        paths = dict.fromkeys(self.paths, common)
        with localcontext(prec=4):
            result = stats.evaluate(paths, self.days, self.benchmarks)
        for item in result.values():
            self.assertEqual((item["low"], item["high"], item["adjusted_p"]), ("0", "0", "1"))

    def test_compounded_omissions_and_direction(self):
        series = self.flat.copy()
        series[0], series[1], series[-1] = D("-.5"), D("1"), D(".25")
        paths = dict(self.paths, base=series)
        result = stats.evaluate(paths, self.days, self.benchmarks)
        self.assertEqual(result, stats.evaluate(paths, self.days, dict(reversed(list(self.benchmarks.items())))))
        item = result["0"]
        omitted = item["omissions"]
        self.assertEqual(len(omitted), 19)
        self.assertEqual(D(omitted["2025"]), 0)
        self.assertAlmostEqual(D(omitted["2008–2009"]), -D("1.25").ln()/16)
        self.assertAlmostEqual(D(omitted["2022"]), -D("1.25").ln()/17)
        self.assertLess(D(item["low"]), 0)
        self.assertEqual(D(item["high"]), 0)

    def test_wrapped_six_month_blocks_and_holm(self):
        starts = stats._draws(216)
        self.assertEqual(len(starts), 4000)
        self.assertTrue(all(len(row) == 36 for row in starts))
        path = [stats._SCALE] + [0]*215
        sample, count = stats._sample(path, [[215]*36]*4000)
        self.assertEqual(D(sample["low"]), 2)
        self.assertEqual(count, 4001)
        adjusted = stats._holm(dict(a=2, b=2, c=3000))
        self.assertEqual(D(adjusted["a"]), D(6)/4001)
        self.assertEqual(adjusted["a"], adjusted["b"])
        self.assertEqual(D(adjusted["c"]), D(3000)/4001)
        self.assertEqual(stats._holm(dict(a=3000, b=4001)), dict(a="1", b="1"))

    def test_independent_deletion_audit(self):
        omitted = {str(y): "0" for y in range(2008, 2026)}
        omitted["2008–2009"] = "0.01"
        with self.assertRaisesRegex(ValueError, "omitted-period"):
            stats._audit_omissions(self.flat, self.flat, self.days, omitted)

    def test_incomplete_and_invalid(self):
        for paths, days, pairs in ((self.paths, self.days[1:], self.benchmarks),
                                   (self.paths, self.days, {}),
                                   (dict(self.paths, base=[]), self.days, self.benchmarks),
                                   (dict(self.paths, base=[D(-1)] + self.flat[1:]), self.days, self.benchmarks)):
            with self.assertRaises(ValueError):
                stats.evaluate(paths, days, pairs)
