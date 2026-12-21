from decimal import Decimal as D, localcontext
import unittest

from quantlab import history_accounts, realized_bills
from quantlab.general_gaps import FULL, WINDOWS


class RealizedBillTests(unittest.TestCase):
    def setUp(self):
        self.days = history_accounts.sessions()
        self.rows = [dict(date=d, net_return="0") for d in self.days]
        self.bills = [dict(date=d, total_return="0" if i else None)
                      for i,d in enumerate(self.days)]
        self.panel = {"BIL":self.bills}

    def test_all_sessions_first_and_last_shocks_and_warmup(self):
        self.rows[self.days.index("2010-12-31")]["net_return"] = "-0.9"
        i = self.days.index("2011-01-03")
        self.bills[i]["total_return"] = "0.03"
        self.rows[i]["net_return"] = "0.01"
        self.rows[i+1]["net_return"] = "0.5"
        self.rows[-1]["net_return"] = "-0.04"
        with localcontext() as ctx:
            ctx.prec = 4
            values = realized_bills.measure(self.panel, self.rows)
        self.assertEqual(set(values), {FULL, *WINDOWS})
        for label, v in values.items():
            count = sum(label[:4] <= d[:4] <= label[-4:] for d in self.days)
            squares = {FULL:"0.002",WINDOWS[0]:"0.0004",WINDOWS[-1]:"0.0016"}.get(label,"0")
            self.assertAlmostEqual(D(v), (252 * D(squares) / count).sqrt(), places=24)

    def test_negative_absolute_return_beating_bills(self):
        self.bills[-1]["total_return"] = "-0.02"
        self.rows[-1]["net_return"] = "-0.01"
        self.assertTrue(all(D(v)==0 for v in realized_bills.measure(self.panel,self.rows).values()))

    def test_missing_misaligned_and_invalid(self):
        for seq, field, value in ((self.rows,"date",self.days[-2]),(self.bills,"date",""),
                                  (self.bills,"total_return","NaN"),(self.rows,"net_return","-1")):
            prior = seq[-1][field]
            seq[-1][field] = value
            with self.assertRaises(ValueError):
                realized_bills.measure(self.panel,self.rows)
            seq[-1][field] = prior
        with self.assertRaises(ValueError):
            realized_bills.measure(self.panel,self.rows[:-1])
