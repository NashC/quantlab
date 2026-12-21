import unittest
from decimal import Context, Decimal as D, localcontext

from quantlab import fixed_audit, history_accounts, lag_execution, matched_bills
from quantlab.general_gaps import FULL, WINDOWS


class FixedAuditTests(unittest.TestCase):
    def test_calendar_and_one_unit_corruption(self):
        for names in (lag_execution.BONDS, lag_execution.GLOBAL):
            panel = dict.fromkeys(names)
            symbols = sorted(names - {"BIL"})
            days = history_accounts.sessions()
            fills = [d for i,d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
            grid = {str(n): {d: matched_bills.allocate(symbols, D(n)/100) for d in fills}
                    for n in range(20,61,10)}
            fixed_audit.verify_grid(panel, grid)
            row = grid["60"].pop(fills[-1])
            with self.assertRaisesRegex(ValueError, "calendar"):
                fixed_audit.verify_grid(panel, grid)
            row[symbols[0]] -= D("1e-24")
            row[symbols[-1]] += D("1e-24")
            grid["60"][fills[-1]] = row
            with self.assertRaisesRegex(ValueError, "weight"):
                fixed_audit.verify_grid(panel, grid)

    def test_bills_and_first_scored_close(self):
        days = history_accounts.sessions()
        # One 2% shortfall at the first scored close. Later gains do not cancel it.
        rows = [dict(date=d, wealth_usd="100" if d < "2011" or d >= "2012" else "99") for d in days]
        panel = {"BIL": [dict(date=d, total_index="100" if d < "2011" else "101") for d in days]}
        risk = dict.fromkeys(WINDOWS, "0")
        with localcontext(Context(prec=60)):
            for label, stop in ((FULL,"2026"),(WINDOWS[0],"2014")):
                count = sum("2011" <= d < stop for d in days)
                risk[label] = str(D(".02") * (D(252)/count).sqrt())
        fixed_audit.verify_risk(panel, rows, risk)
        for wrong in ("0", "NaN", "1"):
            with self.assertRaises(ValueError):
                fixed_audit.verify_risk(panel, rows, {**risk, FULL:wrong})
        rows[-1]["date"] = days[-2]
        with self.assertRaisesRegex(ValueError, "calendar"):
            fixed_audit.verify_risk(panel, rows, risk)
