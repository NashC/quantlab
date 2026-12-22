from unittest import TestCase

from quantlab import action_conflict_batches as batches, explore_returns


def classify(marks, cash=None, splits=None):
    terms = [dict(date=f"2025-01-{6+i:02}", close="100", adjusted_close=str(a),
                  cash=str((cash or {}).get(i,0)) if i else None,
                  split=str((splits or {}).get(i,1)) if i else None) for i,a in enumerate(marks)]
    diagnostics, _ = explore_returns.reconstruct(terms)
    reasons = diagnostics["blockers"]
    visible = reasons[:5]+([f"{len(reasons)-5} additional issues"] if len(reasons)>5 else [])
    row = dict(code="AAA",state="BLOCKED",reasons=visible)
    return batches.diagnose(row,dict(blockers=[]),terms)


class BatchTests(TestCase):
    def test_full_daily_breaches_survive_truncation(self):
        case = classify([100,101,100,101,100,101,100],{2:5},{3:2})
        self.assertEqual(case["batch"],"multiple_event_types")
        self.assertEqual(len(case["daily_breaches"]),6)
        self.assertEqual(case["daily_breaches"]["2025-01-08"],"cash_date")
        self.assertEqual(case["daily_breaches"]["2025-01-09"],"split_date")
        other = classify([100,101])
        self.assertEqual(other["batch"],"no_recorded_action")
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            batches.summarize([case,other])
        other["code"]="BBB"
        summary = batches.summarize([case,other])
        self.assertEqual(summary["by_event"], {"cash_date":1,"split_date":1,"no_recorded_action":5})
        self.assertEqual(summary["corrections_approved"],0)
        self.assertEqual(summary["common_dates"],[dict(day="2025-01-07",affected=2)])

    def test_cumulative_and_mixed_daily_models_are_distinct(self):
        drift = classify([100,"100.009","100.018"])
        self.assertEqual(drift["batch"],"cumulative_drift")
        self.assertEqual(drift["daily_breaches"],{})
        # 100/95, then 1.05. Both days have a daily fit but use different conventions.
        mixed = classify([95,100,105],{1:5,2:5})
        self.assertEqual(mixed["batch"],"mixed_conventions")

    def test_no_fabricated_impact_for_unknown_basis_or_stale_record(self):
        reason = "2025-01-07 Simultaneous distribution and split have ambiguous share basis"
        row = dict(code="AAA",state="BLOCKED",reasons=[reason])
        case = batches.diagnose(row,dict(blockers=[reason]),[])
        self.assertEqual(case["batch"],"share_basis")
        self.assertIsNone(case["worst_daily"])
        with self.assertRaisesRegex(ValueError,"differs"):
            batches.diagnose(row,dict(blockers=["changed"]),[])
        with self.assertRaisesRegex(ValueError,"conflicting"):
            classify([100,100])
