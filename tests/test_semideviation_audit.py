"""Independent hand-calculated P51 examples."""

import unittest
from decimal import Decimal as D

from quantlab import history_accounts, lag_execution, matched_bills, semideviation_audit


def fixture(universe):
    days = history_accounts.sessions()
    flat = [dict(date=day, total_index="100") for day in days]
    panel = dict.fromkeys(universe, flat)
    equal = matched_bills.allocate(universe - {"BIL"}, D(".2"))
    orders = {day: equal.copy() for i, day in enumerate(days) if not i or days[i-1][:7] != day[:7]}
    return panel, orders, days.index(max(orders))


class SemideviationAuditTests(unittest.TestCase):
    def test_oldest_and_latest_losses_exclude_fill_and_positive_return(self):
        panel, orders, i = fixture(lag_execution.BONDS)
        day = max(orders)
        for k in panel.keys() - {"BIL"}:
            rows = panel[k] = panel[k].copy()
            # AGG loses 1% at the left boundary, then rebounds. Others lose
            # 2% on the prior close. A crash at execution cannot affect this fill.
            j = i-126 if k == "AGG" else i-1
            rows[j] = dict(rows[j], total_index="99" if k == "AGG" else "98")
            rows[i] = dict(rows[i], total_index="50")
            orders[day][k] = D(".16") if k == "AGG" else D(".08")
        semideviation_audit.verify(panel, orders)
        orders[day]["AGG"] -= D("1e-24")
        orders[day]["TLT"] += D("1e-24")
        with self.assertRaisesRegex(ValueError, "weight mismatch"):
            semideviation_audit.verify(panel, orders)

    def test_zero_risk_fallback_and_calendar(self):
        panel, orders, i = fixture(lag_execution.GLOBAL)
        name = min(panel.keys() - {"BIL"})
        panel[name] = panel[name].copy()
        panel[name][i-1] = dict(panel[name][i-1], total_index="80")
        semideviation_audit.verify(panel, orders)
        panel[name][i-1]["date"] = panel[name][i]["date"]
        with self.assertRaisesRegex(ValueError, "session calendar"):
            semideviation_audit.verify(panel, orders)
        orders.pop(max(orders))
        with self.assertRaisesRegex(ValueError, "monthly calendar"):
            semideviation_audit.verify(panel, orders)

    def test_full_history_cross_check_using_separate_inputs(self):
        from decimal import localcontext
        from quantlab import semideviation_orders

        panel, _, _ = fixture(lag_execution.BONDS)
        with localcontext(prec=65):
            for n, name in enumerate(sorted(panel)):
                previous = None
                rows = []
                for i, row in enumerate(panel[name]):
                    level = D(1000 + (i * (n + 1) % 37))
                    change = format(level / previous - 1, "f") if previous else None
                    rows.append(dict(row, total_index=str(level), total_return=change))
                    previous = level
                panel[name] = rows
        orders = semideviation_orders.build(panel)
        semideviation_audit.verify(panel, orders)
        # Alter only index evidence, leaving strategy input returns untouched.
        panel["AGG"][100]["total_index"] = "100"
        with self.assertRaisesRegex(ValueError, "weight mismatch"):
            semideviation_audit.verify(panel, orders)


class ComparatorAuditTests(unittest.TestCase):
    def test_equal_remainder(self):
        panel, orders, _ = fixture(lag_execution.BONDS)
        semideviation_audit.verify_equal(panel, orders)
        next(iter(orders.values()))["BIL"] = D(".21")
        with self.assertRaises(ValueError):
            semideviation_audit.verify_equal(panel, orders)

    def test_fixed_and_revised_omissions(self):
        from quantlab.general_gaps import FULL
        row = dict(cagr="0", max_drawdown=".2")
        case = dict(paths={"d":row}, control=dict(omissions={"d":row},
                    baseline=dict(periods={FULL:dict(total_return="1", max_drawdown=".1")})))
        effect = dict(wealth_pct="50", fixed_wealth_pct="50", drawdown_pp="10", fixed_drawdown_pp="10")
        summary = dict(elapsed_days=5479, details={"d":effect})
        semideviation_audit.verify_losses(case, summary)
        effect["fixed_wealth_pct"] = "49"
        with self.assertRaises(ValueError):
            semideviation_audit.verify_losses(case, summary)
