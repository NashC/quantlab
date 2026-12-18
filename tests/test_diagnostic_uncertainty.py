"""Synthetic checks of the paired circular moving block bootstrap."""

from decimal import Decimal as D, localcontext
import random
import unittest

from quantlab import diagnostic_uncertainty as uncertainty


class DiagnosticUncertaintyTests(unittest.TestCase):
    def test_against_explicit_month_samples(self):
        self.assertEqual(uncertainty.BLOCKS, (3, 6, 12))
        for metric, n in (("mae", 107), ("growth", 108)):
            changes = [(i // 5 * 7) % 17 - 8 for i in range(n)]
            values = [D(x) / 1000 for x in changes]
            result = uncertainty.evaluate(values, metric=metric)
            self.assertEqual(result["metric"], metric)
            self.assertEqual(result["observations"], n)
            self.assertEqual((result["seed"], result["replicates"]), (2303, 5000))
            self.assertEqual([b["months"] for b in result["blocks"]], [3, 6, 12])
            rng = random.Random(2303)
            for block in result["blocks"]:
                width = block["months"]
                sums = []
                for _ in range(5000):
                    sample = []
                    while len(sample) < n:
                        start = rng.randrange(n)
                        sample.extend(changes[(start + j) % n] for j in range(width))
                    sums.append(sum(sample[:n]))
                sums.sort()
                wins = sum(x < 0 if metric == "mae" else x > 0 for x in sums)
                self.assertEqual(D(block["favorable_fraction"]), D(wins) / 5000)
                with localcontext() as ctx:
                    ctx.prec = 80
                    for actual, total in ((result["estimate"], sum(changes)),
                                          (block["lower"], sums[124]), (block["upper"], sums[4874])):
                        mean = D(total) / (1000 * n)
                        expected = mean if metric == "mae" else (12 * mean).exp() - 1
                        self.assertAlmostEqual(D(actual), expected, delta=D("1e-50"))

    def test_precision_replay_and_strict_ties(self):
        state = random.getstate()
        values = [D("0.1"), D("-0.1"), D(0)] * 36
        original = uncertainty.evaluate(values, metric="growth")
        with localcontext() as ctx:
            ctx.prec = 4
            self.assertEqual(uncertainty.evaluate(values, metric="growth"), original)
            tiny = uncertainty.evaluate([D("1e-70")] * 108, metric="growth")
        self.assertEqual(random.getstate(), state)
        for block in original["blocks"]:
            self.assertEqual((block["lower"], block["upper"], block["favorable_fraction"]), ("0", "0", "0"))
        for block in tiny["blocks"]:
            self.assertEqual(D(block["lower"]), D("1.2e-69"))
            self.assertEqual(block["upper"], tiny["estimate"])
            self.assertEqual(block["favorable_fraction"], "1")

    def test_rounded_ties_change_only_favorable_share(self):
        tiny = [D("1e-48")] * 108
        result = uncertainty.evaluate(tiny, metric="growth", growth_tolerance=D("1e-40"))
        self.assertGreater(D(result["estimate"]), 0)
        for row in result["blocks"]:
            self.assertEqual(row["favorable_fraction"], "0")
            self.assertEqual(row["lower"], result["estimate"])
        for tolerance in (D("-1"), D("NaN"), "0"):
            with self.assertRaisesRegex(ValueError, "tolerance"):
                uncertainty.evaluate(tiny, metric="growth", growth_tolerance=tolerance)

    def test_bad_metric_length_and_values(self):
        for metric, values in (("other", [D(0)] * 108), ("growth", [D(0)] * 107), ("mae", [D(0)] * 108),
                               ("mae", [0.0] * 107), ("growth", [D("NaN")] * 108), ("mae", [D("Inf")] * 107)):
            with self.assertRaises(ValueError):
                uncertainty.evaluate(values, metric=metric)
