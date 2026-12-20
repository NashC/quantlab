"""Check P49 vectorized omissions against full Decimal ledgers."""
from decimal import Decimal as D
import unittest

from quantlab import history_accounts, lag_execution, reset_omit
from quantlab.general_gaps import FULL


class ResetOmitTests(unittest.TestCase):
    def test_irregular_delayed_resets_and_last_trade(self):
        days = history_accounts.sessions()
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
        panel = dict.fromkeys(lag_execution.BONDS, flat)
        panel["AGG"] = [r if r["date"] < "2011-01-10" else
                        dict(r, close="80", total_index="0.8",
                             total_return="-0.2" if r["date"] == "2011-01-10" else "0") for r in flat]
        def weights(d):
            a = D("0.8") if d == "2011-01-03" else D("0.1")
            return dict(dict.fromkeys(panel, D(0)), BIL=1-a, AGG=a)
        orders = {d: weights(d) for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]}
        selected = {days[0], "2010-12-01", "2011-01-03", "2025-12-01"}
        def account(schedule):
            return lag_execution.evaluate(panel, orders, schedule, 1)[0]
        base = account(selected)
        result = reset_omit.evaluate(panel, orders, selected, 1, base)
        self.assertEqual(set(result), {"2011-01-03", "2025-12-01"})
        for day, metrics in result.items():
            expected = account(selected - {day})["periods"][FULL]
            for field in ("cagr", "max_drawdown"):
                self.assertAlmostEqual(float(metrics[field]), float(expected[field]), places=11)
        from quantlab import reset_audit
        reset_audit.verify(panel, orders, selected, 1, result)
        result["2025-12-01"]["max_drawdown"] = "0.93"
        with self.assertRaisesRegex(ValueError, "Omission path"):
            reset_audit.verify(panel, orders, selected, 1, result)
        base["periods"][FULL]["cagr"] = "0.3"
        with self.assertRaises(ValueError):
            reset_omit.evaluate(panel, orders, selected, 1, base)

    def test_reject_wrong_universe(self):
        with self.assertRaises(ValueError):
            reset_omit.evaluate({}, {}, set(), 0, {})
