from decimal import Decimal as D
import unittest

from quantlab import bond_regimes, history_accounts
from quantlab.explore_matched import GROUPS


class BondRegimesTests(unittest.TestCase):
    def setUp(self):
        self.days = history_accounts.sessions()
        self.panel = {name: [dict(date=d, total_index="100") for d in self.days]
                      for name in [*GROUPS["bonds"].split(), "BIL"]}

    def ledger(self, events):
        value = D(10000)
        rows = []
        for day in self.days:
            change = D(events.get(day, "0"))
            value *= 1 + change
            rows.append(dict(date=day, wealth_usd=str(value), net_return=str(change)))
        return rows

    def test_prior_close_and_strict_wins(self):
        monthly = self.ledger({})
        selective = self.ledger({"2010-12-31": "1", "2011-01-03": "0.1", "2011-02-01": "-0.2"})
        i = self.days.index("2011-01-03")
        self.panel["TLT"][i-1]["total_index"] = "101"
        self.panel["TLT"][i]["total_index"] = "90"
        result = bond_regimes.evaluate(self.panel, monthly, selective)
        self.assertEqual(result["leading"]["wins"], 1)
        self.assertEqual(result["lagging"]["wins"], 0)
        self.assertAlmostEqual(D(result["leading"]["gap"]), D("1.1").ln())
        self.assertAlmostEqual(D(result["lagging"]["gap"]), D("0.8").ln())
        self.panel["BIL"][i-64]["total_index"] = "90"
        result = bond_regimes.evaluate(self.panel, monthly, selective)
        self.assertEqual(result["lagging"]["wins"], 1)

    def test_independent_periods_and_groups(self):
        from quantlab import bond_periods, bond_audit
        m, s = self.ledger({}), self.ledger({"2012-01-03":"0.1", "2020-03-02":"-0.05"})
        result = dict(years=bond_periods.evaluate(m,s), regimes=bond_regimes.evaluate(self.panel,m,s))
        bond_audit.verify(self.panel,m,s,result)
        result["years"]["2012"]["relief"] = "1"
        with self.assertRaises(ValueError):
            bond_audit.verify(self.panel,m,s,result)

    def test_ties_and_bad_calendar(self):
        rows = self.ledger({})
        result = bond_regimes.evaluate(self.panel, rows, rows)
        self.assertEqual(result["lagging"], dict(months=180, wins=0, gap="0"))
        self.assertEqual(result["leading"]["months"], 0)
        self.panel["AGG"][0]["date"] = self.days[1]
        with self.assertRaisesRegex(ValueError, "calendar"):
            bond_regimes.evaluate(self.panel, rows, rows)
