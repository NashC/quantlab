from decimal import Decimal, localcontext
import unittest

from quantlab.feedback_effects import compare
from quantlab.general_gaps import FULL, WINDOWS


def account(growth, cost):
    periods = {w: dict(cagr=growth, max_drawdown=".05", total_return=".1", turnover="1")
               for w in (FULL, *WINDOWS)}
    return dict(ledger_sha256="a"*64, mean_bil=".2", cost_usd=cost, periods=periods)


class FeedbackEffectsTests(unittest.TestCase):
    def test_decision_changes_and_paired_growth(self):
        before = {"2008-01-02", "2010-12-01", "2011-01-03", "2011-03-01"}
        after = frozenset({"2008-01-02", "2009-01-02", "2011-03-01", "2011-02-01", "2025-12-01"})
        with localcontext(prec=2):
            result = compare(before, after, account(".03", "15"), account(".0312345", "12"),
                             account(".04", "23"))
        self.assertEqual(result["added"], ["2011-02-01", "2025-12-01"])
        self.assertEqual(result["skipped"], ["2011-01-03"])
        self.assertEqual((result["warmup_changes"], result["frozen_count"], result["revised_count"]),
                         (2, 2, 3))
        self.assertEqual(Decimal(result["vs_frozen"]["growth_pp"]), Decimal(".12345"))
        self.assertEqual(Decimal(result["vs_monthly"]["growth_pp"]), Decimal("-.87655"))
        self.assertEqual(result["vs_frozen"]["cost_usd"], "-3")
        self.assertEqual(result["vs_monthly"]["wins"], 0)

    def test_unchanged_and_invalid_dates(self):
        a = account(".03", "15")
        selected = {"2008-01-02", "2011-01-03"}
        same = compare(selected, selected, a, a, a)
        self.assertEqual((same["added"], same["skipped"], same["warmup_changes"]), ([], [], 0))
        for invalid in ({"2011-01-03"}, selected | {"2011-01-04"}, selected | {"2026-01-02"}):
            with self.assertRaises(ValueError):
                compare(selected, invalid, a, a, a)
