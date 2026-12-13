"""Independent arithmetic and read-only receipt replay for P10.3."""

import math
import unittest
from fractions import Fraction

import test_historical_audit as fixtures
from quantlab.codec import digest, json_bytes
from quantlab.price_impact import _compare, _metrics, impact


DAYS = ("2007-05-30", "2007-05-31", "2007-06-01")


def bars(raw, adjusted=None):
    return [dict(date=d, close=str(p), adjusted_close=str(a))
            for d, p, a in zip(DAYS, raw, adjusted or raw, strict=True)]


class ImpactTests(unittest.TestCase):
    def test_reversal_with_identical_endpoints(self):
        # Returns of -20%, +25% and 0%, 0%. Sample standard deviation is
        # the absolute spread of these two returns divided by sqrt(2).
        a, b = bars([100, 80, 100]), bars([100, 100, 100])
        result = _metrics(DAYS, a, b, {})
        self.assertEqual(result["return_gap_bp"], "0")
        self.assertEqual(result["drawdown_gap_bp"], "2000")
        self.assertEqual(result["worst_daily_gap_bp"], "2500")
        self.assertEqual(result["worst_daily_date"], DAYS[2])
        self.assertEqual(result["daily_gaps_over_one_bp"], 2)
        self.assertEqual(result["drawdown_dates"]["candidate"], DAYS[:2])
        self.assertEqual(result["drawdown_dates"]["reference"], (None, None))
        self.assertAlmostEqual(float(result["volatility_gap_bp"]), 4500 * math.sqrt(126), places=6)
        reverse = _metrics(DAYS, b, a, {})
        for key in ("volatility_gap_bp", "drawdown_gap_bp", "worst_daily_gap_bp"):
            self.assertEqual(float(reverse[key]), -float(result[key]))

    def test_reverse_split_common_to_both_and_adjusted_scale_invariance(self):
        a, b = bars([50, 100, 110], [10, 11, 12]), bars([50, 100, 100], [100, 110, 120])
        price = _metrics(DAYS, a, b, {DAYS[1]: Fraction(1, 2)})
        self.assertEqual(price["return_gap_bp"], "1000")
        self.assertEqual(price["drawdown_gap_bp"], "0")
        self.assertEqual(price["daily_gaps_over_one_bp"], 1)
        adjusted = _metrics(DAYS, a, b)
        self.assertIsNone(adjusted["worst_daily_date"])
        self.assertEqual(adjusted["return_gap_bp"], "0")
        self.assertEqual(adjusted["volatility_gap_bp"], "0")

    def test_withhold_incomplete_and_unexpected_dates(self):
        a = bars([100, 100, 100])
        panel = dict(bars=a, splits=[])
        for n, extra in ((2, 0), (3, 1)):
            check = dict(closes=dict(compared=n), coverage=dict(reference=dict(unexpected=extra)))
            self.assertEqual(_compare(DAYS, panel, a[:n], True, check), (None, None))
        with self.assertRaisesRegex(ValueError, "aligned"):
            _metrics(DAYS, a, a[::-1], {})

    def test_exact_bp_boundary_and_equal_peak(self):
        a = bars([10000, 10000, 9999])
        result = _metrics(DAYS, a, bars([100, 100, 100]), {})
        self.assertEqual(result["daily_gaps_over_one_bp"], 0)
        self.assertEqual(result["worst_daily_gap_bp"], "-1")
        self.assertEqual(result["drawdown_dates"]["candidate"], DAYS[1:])

    def test_pinned_audit_replay_and_tampering(self):
        case = fixtures.HistoricalAuditTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        report = case.run_audit(case.more)
        path = case.home / "audit.json"
        path.write_bytes(json_bytes(report))
        result = impact(case.home, path)
        self.assertEqual(result["audit_sha256"], digest(path.read_bytes()))
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["summary"], dict(price_funds=3, incomplete_price_funds=7, adjusted_funds=3))
        self.assertIsNone(result["funds"]["VNQ"]["price"])
        self.assertIsNone(result["funds"]["BIL"]["adjusted"]["volatility_gap_bp"])
        self.assertEqual(result["funds"]["BIL"]["price"]["return_gap_bp"], "0")
        report["funds"]["BIL"]["reversals"] = 1
        path.write_bytes(json_bytes(report))
        with self.assertRaisesRegex(ValueError, "diagnostics"):
            impact(case.home, path)
        report["funds"]["BIL"]["reversals"] = 0
        report["funds"]["BIL"]["diagnostic_sha256"] = "0" * 64
        path.write_bytes(json_bytes(report))
        with self.assertRaisesRegex(ValueError, "diagnostics"):
            impact(case.home, path)
        report["captures"][case.pilot[1]]["receipt"] = "0" * 64
        path.write_bytes(json_bytes(report))
        with self.assertRaisesRegex(ValueError, "receipt"):
            impact(case.home, path)
