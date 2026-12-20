from decimal import Decimal as D
import unittest

from quantlab import feedback_orders, history_accounts, lag_execution, missed_orders


def fixture():
    days = history_accounts.sessions()
    flat = [dict(date=d, total_index="1") for d in days]
    panel = dict.fromkeys(lag_execution.BONDS, flat)
    orders = {}
    for i,d in enumerate(days):
        if i and d[:7] == days[i-1][:7]:
            continue
        weight = D("0.5") if "2011" <= d < "2025-12" else D(0)
        orders[d] = dict(dict.fromkeys(panel, D(0)), BIL=1-weight, AGG=weight)
    return days, panel, orders


class MissedOrderTests(unittest.TestCase):
    def test_reconsider_next_month_last_month_and_inclusive_boundary(self):
        days, panel, orders = fixture()
        for day in orders:
            if day >= "2011-02" and day < "2025-12":
                orders[day].update(BIL=D(".8"), AGG=D(".2"))
        selected = {days[0], "2011-01-03", "2011-02-01", "2025-12-01"}
        schedules = missed_orders.build(panel, orders, selected, 5)
        self.assertEqual(schedules, {
            "2011-01-03": selected - {"2011-01-03"},
            "2011-02-01": selected - {"2011-02-01"} | {"2011-03-01"},
            "2025-12-01": selected - {"2025-12-01"},
        })

    def test_drift_starts_at_actual_delayed_fill(self):
        days, panel, orders = fixture()
        # Missing January shifts the purchase to February. Only a same-day
        # February buyer experiences the jump and crosses the March threshold.
        panel["AGG"] = [dict(date=d, total_index="4" if d >= "2011-02-02" else "1") for d in days]
        for lag in (0, 1, 5):
            selected = feedback_orders.build(panel, orders, lag)
            result = missed_orders.build(panel, orders, selected, lag)["2011-01-03"]
            expected = {days[0], "2011-02-01", "2025-12-01"}
            if lag == 0:
                expected.add("2011-03-01")
            self.assertEqual(result, expected)

    def test_baseline_mismatch(self):
        days, panel, orders = fixture()
        with self.assertRaisesRegex(ValueError, "P48 baseline"):
            missed_orders.build(panel, orders, {days[0]}, 1)
