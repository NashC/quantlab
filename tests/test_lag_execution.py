"""P47 synthetic timing and unchanged parent account checks."""
from decimal import Decimal as D
import unittest

from quantlab import fee_execution, history_accounts, lag_execution
from quantlab.resilience_execution import Engine


def fixture(symbols, ticker):
    days = history_accounts.sessions()
    months = [d for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]]
    flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                 cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
    panel = dict.fromkeys(symbols, flat)
    # The old BIL position participates in the first session after the original close.
    panel["BIL"] = [r if r["date"] <= "2011-01-03" else
                    dict(r, close="110", total_index="1.1",
                         total_return="0.1" if r["date"] == "2011-01-04" else "0") for r in flat]
    orders = {d: {s:D(int(s == ("BIL" if d < "2011" else ticker))) for s in symbols} for d in months}
    return panel, orders


class LagTests(unittest.TestCase):
    def test_irregular_selection_lag_zero_and_five(self):
        panel, orders = fixture(lag_execution.BONDS, "AGG")
        selected = {min(orders), "2011-01-03", "2025-12-01"}
        expected = fee_execution.evaluate(panel, orders, selected, 5)[0]
        self.assertEqual(lag_execution.evaluate(panel, orders, selected, 0)[0], expected)
        later, rows = lag_execution.evaluate(panel, orders, selected, 5)
        self.assertEqual([r["date"] for r in rows if r["action"] != "hold"],
                         ["2008-01-02", "2011-01-10", "2025-12-08"])
        shock = next(r for r in rows if r["date"] == "2011-01-04")
        self.assertEqual(D(shock["net_return"]), D(".1"))
        from quantlab import lag_audit
        lag_audit.verify(panel, orders, selected, 5, later, rows=rows)
        shock["wealth_usd"] = "10001"
        with self.assertRaisesRegex(ValueError,"Independent mix mismatch"):
            lag_audit.verify(panel, orders, selected, 5, later, rows=rows)
        self.assertAlmostEqual(D(later["cost_usd"]), D(expected["cost_usd"]) * D("1.1"))

    def test_global_full_lag_one_matches_existing_delay(self):
        panel, orders = fixture(lag_execution.GLOBAL, "GLD")
        expected = Engine(panel, universe=panel.keys()).ledger(orders, 5, "delay")
        actual = lag_execution.evaluate(panel, orders, frozenset(orders), 1)[1]
        self.assertEqual(actual, expected)

    def test_reject_invalid_lag_or_selection(self):
        panel, orders = fixture(lag_execution.BONDS, "AGG")
        for lag in (True, 0.0, -1, 2, 6):
            with self.assertRaises(ValueError):
                lag_execution.evaluate(panel, orders, set(orders), lag)
        with self.assertRaises(ValueError):
            lag_execution.evaluate(panel, orders, None, 1)
        with self.assertRaises(ValueError):
            Engine(panel, universe=panel.keys()).ledger(orders, 5, "delay", selected_lag=1)
