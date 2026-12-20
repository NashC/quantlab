from decimal import Decimal as D
import unittest

from quantlab import band_orders, feedback_orders, history_accounts, lag_execution


def fixture(universe, ticker):
    days = history_accounts.sessions()
    months = [d for i, d in enumerate(days) if not i or days[i-1][:7] != d[:7]]
    flat = [dict(date=d, total_index="1") for d in days]
    panel = dict.fromkeys(universe, flat)
    orders = {d: dict(dict.fromkeys(universe, D(0)), BIL=D(".5")) for d in months}
    for weights in orders.values():
        weights[ticker] = D(".5")
    orders[months[0]].update({"BIL": D(1), ticker: D(0)})
    return panel, orders, days, months


class FeedbackOrdersTests(unittest.TestCase):
    def test_lag_changes_next_decision_only_after_actual_fill(self):
        for universe, ticker in ((lag_execution.BONDS, "AGG"), (lag_execution.GLOBAL, "GLD")):
            panel, orders, days, months = fixture(universe, ticker)
            # A fourfold jump on February's second session occurs before a delayed
            # buyer acquires the ETF. Only the on-time buyer drifts to 80%.
            jump = days.index(months[1]) + 1
            panel[ticker] = [dict(date=d, total_index="4" if i >= jump else "1")
                             for i,d in enumerate(days)]
            original = band_orders.build(panel, orders, 20)
            self.assertEqual(original, set(months[:3]))
            self.assertEqual(feedback_orders.build(panel, orders, 0), original)
            for lag in (1,5):
                self.assertEqual(feedback_orders.build(panel, orders, lag), set(months[:2]))
            panel[ticker][jump]["total_index"] = "1"
            self.assertEqual(feedback_orders.build(panel, orders, 1), original)
            self.assertEqual(feedback_orders.build(panel, orders, 5), set(months[:2]))

    def test_entry_stays_fixed_and_boundary_is_inclusive(self):
        panel, orders, days, months = fixture(lag_execution.BONDS, "AGG")
        orders[months[0]] = orders[months[1]].copy()
        # Three to seven gives 70% AGG at January end. A reversal at
        # February's first close cannot change the decision made before it.
        panel["AGG"] = [dict(date=d, total_index="7" if i and d < months[1] else "3")
                        for i,d in enumerate(days)]
        for lag in (0,1,5):
            self.assertEqual(feedback_orders.build(panel, orders, lag), set(months[:2]))
        panel["AGG"][days.index(months[1])-1]["total_index"] = "6.9999999999999999999999999"
        self.assertEqual(feedback_orders.build(panel, orders, 5), {months[0]})

    def test_invalid_lag_and_panel(self):
        panel, orders, _, _ = fixture(lag_execution.BONDS, "AGG")
        for lag in (True, 1.0, -1, 2):
            with self.assertRaises(ValueError):
                feedback_orders.build(panel, orders, lag)
        panel["BIL"][0]["total_index"] = "0"
        with self.assertRaises(ValueError):
            feedback_orders.build(panel, orders, 1)
