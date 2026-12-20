from datetime import date
from decimal import Decimal as D
import unittest

from quantlab import history_accounts, lag_audit
from quantlab.general_gaps import FULL, WINDOWS


class LagAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        flat = [dict(date=d, total_index="1") for d in cls.days]
        cls.panel = dict.fromkeys("BIL AGG A B C D E F G H".split(), flat)
        cls.panel["AGG"] = [
            dict(date=d, total_index="4" if d >= "2011-01-10" else "2" if d >= "2011-01-04" else "1")
            for d in cls.days]
        bills = dict(dict.fromkeys(cls.panel, D(0)), BIL=D(1))
        bonds = dict(dict.fromkeys(cls.panel, D(0)), AGG=D(1))
        cls.orders = {d: bonds if d >= "2011" else bills for i,d in enumerate(cls.days)
                      if i == 0 or d[:7] != cls.days[i-1][:7]}
        cls.selected = {cls.days[0], "2011-01-03"}

    def account(self, lag):
        # One all-bills to all-AGG switch. The buyer misses both jumps at a five-session delay.
        after = .9995 / 1.0005
        growth = after * {0: 4, 1: 2, 5: 1}[lag]
        periods = {}
        for label in (FULL, *WINDOWS):
            if label.startswith("2011"):
                last = max(d for d in self.days if d[:4] == label[-4:])
                elapsed = (date.fromisoformat(last) - date(2010,12,31)).days
                periods[label] = dict(max_drawdown=1-after, turnover=1+after, total_return=growth-1,
                                      cagr=growth**(365.25/elapsed)-1)
            else:
                periods[label] = dict.fromkeys(("max_drawdown","turnover","total_return","cagr"), 0)
        return dict(periods=periods, cost_usd=10000/1.0005*(1-after),
                    mean_bil=lag/sum(d >= "2011" for d in self.days))

    def test_weekend_and_skipped_months(self):
        for lag in (0,1,5):
            lag_audit.verify(self.panel, self.orders, self.selected, lag, self.account(lag))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            lag_audit.verify(self.panel, self.orders, self.selected, 5, self.account(1))
        account = self.account(5)
        account["periods"][WINDOWS[-1]]["turnover"] = 1
        with self.assertRaisesRegex(ValueError, "mismatch"):
            lag_audit.verify(self.panel, self.orders, self.selected, 5, account)

    def test_bad_calendar_or_fill(self):
        for selected, lag in ((self.selected, True), (self.selected, 2), ({"2011-01-03"}, 1),
                              (self.selected | {"2011-01-04"}, 0)):
            with self.assertRaises(ValueError):
                lag_audit.verify(self.panel, self.orders, selected, lag, {})
        with self.assertRaisesRegex(ValueError, "calendar"):
            lag_audit.verify(dict(self.panel, AGG=self.panel["AGG"][1:]), self.orders, self.selected, 1, {})
