from datetime import date
from decimal import Decimal as D, localcontext
import unittest

from quantlab import bond_periods, history_accounts


def ledger(events):
    value = D(10000)
    rows = []
    for day in history_accounts.sessions():
        change = D(events.get(day, "0"))
        value *= 1 + change
        rows.append(dict(date=day, net_return=str(change), wealth_usd=str(value)))
    return rows


class BondPeriodTests(unittest.TestCase):
    def test_continuing_peak_and_retained_intervals(self):
        monthly = ledger({"2010-12-31": "2", "2011-01-03": "-0.2",
                          "2012-01-03": "1", "2013-01-02": "-0.25"})
        selective = ledger({})
        with localcontext(prec=6):
            results = bond_periods.evaluate(monthly, selective)
        self.assertEqual(set(results), set(map(str, range(2011, 2026))))
        self.assertEqual(D(results["2012"]["relief"]), D("0.40"))
        self.assertEqual(D(results["2011"]["relief"]), D("0.25"))
        self.assertEqual(D(results["2013"]["relief"]), D("0.2"))
        self.assertLess(D(results["2025"]["growth"]), 0)
        elapsed = ((date(2011,12,30) - date(2010,12,31)).days
                   + (date(2025,12,31) - date(2012,12,31)).days)
        self.assertAlmostEqual(float(results["2012"]["growth"]), 1 - .6 ** (365.25 / elapsed))

    def test_misalignment_or_inconsistent_ledger(self):
        rows = ledger({})
        with self.assertRaises(ValueError):
            bond_periods.evaluate(rows, rows[:-1])
        for update in (dict(date="2009-02-01"), dict(net_return="0.01"), dict(wealth_usd="0")):
            damaged = [dict(rows[0], **update), *rows[1:]]
            with self.assertRaises(ValueError):
                bond_periods.evaluate(rows, damaged)
