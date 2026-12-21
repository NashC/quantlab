from decimal import Decimal as D, localcontext
import unittest

from quantlab import history_accounts, lag_execution, matched_bills
from quantlab.downmatch_metrics import summarize


class MatchMetricsTests(unittest.TestCase):
    def setUp(self):
        dates = history_accounts.sessions()
        self.matched, self.stats = {}, {}
        for i, day in enumerate(dates):
            if not i or day[:7] != dates[i-1][:7]:
                if i <= 126:
                    self.assign(day, "warmup", "0", "0", ".2")
                else:
                    self.assign(day, "matched", ".005", ".01", ".5")

    def assign(self, day, state, target, unit, reserve):
        self.matched[day] = matched_bills.allocate(lag_execution.BONDS - {"BIL"}, D(reserve))
        self.stats[day] = dict(state=state, target=target, unit=unit)

    def test_post_warmup_only_and_daily_basis_points(self):
        self.assign("2010-12-01", "capped", ".10", ".01", ".2")
        self.assign("2011-01-03", "capped", ".009", ".01", ".2")
        self.assign("2011-02-01", "zero", "0", "0", "1")
        self.assign("2025-12-01", "capped", ".008", "0", ".2")
        with localcontext() as ctx:
            ctx.prec = 4
            result = summarize(self.matched, self.stats)
        self.assertEqual(result["total"], 180)
        self.assertEqual(result["capped"], 2)
        self.assertEqual(D(result["mean_gap_bp"]), D(".5"))
        self.assertEqual(D(result["worst_gap_bp"]), 80)
        self.assertEqual(D(result["mean_bil"]) * 180, D("89.9"))

    def test_exact_boundary_and_fractional_exposure(self):
        self.assign("2011-01-03", "matched", ".008", ".01", ".2")
        self.assign("2011-02-01", "matched", ".01", ".03", ".666666666666666666666667")
        result = summarize(self.matched, self.stats)
        self.assertEqual(result["capped"], 0)
        self.assertEqual(D(result["worst_gap_bp"]), D("1e-22"))

    def test_reject_invalid_risk_calendar_and_mismatched_reserve(self):
        for value in ("NaN", "-1", "bad", ".004"):
            self.stats["2011-01-03"]["target"] = value
            with self.assertRaises(ValueError):
                summarize(self.matched, self.stats)
        del self.stats["2011-01-03"]
        with self.assertRaises(ValueError):
            summarize(self.matched, self.stats)

    def test_report_reconstruction(self):
        stripped = {day: {"BIL": row["BIL"]} for day, row in self.matched.items()}
        self.assertEqual(summarize(stripped, self.stats), summarize(self.matched, self.stats))
        stripped["2011-01-03"]["BIL"] = D(".1")
        with self.assertRaises(ValueError):
            summarize(stripped, self.stats)

    def test_half_even_and_independent_summary(self):
        from quantlab.downmatch_audit import verify_summary
        day = "2011-01-03"
        self.assign(day, "matched", ".4999999999999999999999995", "1", ".5")
        result = summarize(self.matched, self.stats)
        verify_summary(self.matched, self.stats, result)
        result["mean_gap_bp"] = "0"
        with self.assertRaisesRegex(ValueError, "Independent P52"):
            verify_summary(self.matched, self.stats, result)
        self.assign(day, "matched", ".4999999999999999999999995", "1", ".500000000000000000000001")
        with self.assertRaises(ValueError):
            summarize(self.matched, self.stats)
