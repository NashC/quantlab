from decimal import Decimal as D
import unittest

from quantlab import history_accounts, lag_execution, missed_paths
from quantlab.general_gaps import FULL


class MissedPathTests(unittest.TestCase):
    def setUp(self):
        days = history_accounts.sessions()
        self.entry = days[0]
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
        self.panel = dict.fromkeys(lag_execution.BONDS, flat)
        self.panel["AGG"] = [r if r["date"] < "2011-02-02" else
                             dict(r, close="80", total_index="0.8",
                                  total_return="-0.2" if r["date"] == "2011-02-02" else "0") for r in flat]
        def weights(d):
            a = D(".2") if "2011" <= d < "2012" else D(".4") if d >= "2013" else D(0)
            return dict(dict.fromkeys(self.panel, D(0)), BIL=1-a, AGG=a)
        self.orders = {d: weights(d) for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]}

    def test_delayed_tie_and_followup_against_decimal(self):
        # The missed January entry is made up in February at the delayed
        # close, after the drop. Trading in January instead leaves too little
        # AGG to trigger an exit in 2012, so the later path also differs.
        cases = {"2011-01-03":{self.entry,"2011-02-01","2012-01-03","2013-01-02"},
                 "2013-01-02":{self.entry,"2011-01-03","2013-02-01"}}
        actual = missed_paths.evaluate(self.panel,self.orders,cases,1)
        for day, selected in cases.items():
            expected = lag_execution.evaluate(self.panel,self.orders,selected,1)[0]["periods"][FULL]
            for k,v in actual[day].items():
                self.assertAlmostEqual(float(v), float(expected[k]), places=11)

        from quantlab import missed_audit
        missed_audit.verify(self.panel, self.orders, cases, 1, actual)
        actual["2011-01-03"]["cagr"] = "0.9"
        with self.assertRaisesRegex(ValueError, "interval audit"):
            missed_audit.verify(self.panel, self.orders, cases, 1, actual)

    def test_invalid_followup_or_spurious_omission(self):
        for cases in ({"2011-01-03":{self.entry}}, {"2010-01-04":{self.entry}}):
            with self.assertRaises(ValueError):
                missed_paths.evaluate(self.panel,self.orders,cases,1)
