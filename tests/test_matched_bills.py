from decimal import Decimal as D, localcontext
import unittest

from quantlab import dynamic_walk, matched_bills


class MatchedBillsTests(unittest.TestCase):
    def setUp(self):
        self.days = [slot["fill_date"] for slot in dynamic_walk.schedule(dynamic_walk.sessions())]
        self.symbols = "EWA EWC EWG EWJ EWW EWZ EWT EWY EZA GLD SLV DBC DBA DBB DBO GDX VNQ TIP".split()

    def orders(self, n=9):
        row = dict.fromkeys(self.symbols[:n], D(0))
        return {day: dict(row, BIL=D(".2"), EWA=D(".8")) for day in self.days}

    def test_matching_and_ties(self):
        for n in (9, 18):
            source = self.orders(n)
            source[self.days[1]].update(BIL=D(1), EWA=D(0))
            source[self.days[-1]].update(BIL=D("0.999999999999999999999999"), EWA=D("1e-24"))
            with localcontext(prec=4):
                result = matched_bills.build(source)
            self.assertEqual(list(result), self.days)
            for day, row in result.items():
                self.assertEqual(row["BIL"], source[day]["BIL"])
                self.assertEqual(sum(row.values()), 1)
                risky = [row[key] for key in sorted(self.symbols[:n])]
                self.assertEqual(risky, sorted(risky, reverse=True))
                self.assertLessEqual(max(risky)-min(risky), D("1e-24"))
                self.assertTrue(all(w == w.quantize(D("1e-24")) for w in risky))
            self.assertEqual(result[self.days[-1]][min(self.symbols[:n])], D("1e-24"))

    def test_fixed_is_independent_of_monthly_targets(self):
        source = self.orders()
        source[self.days[-1]].update(BIL=D(".9"), EWA=D(".1"))
        orders = matched_bills.build(source, fixed=D(".30"))
        first = orders[self.days[0]]
        self.assertEqual(first["BIL"], D(".3"))
        self.assertTrue(all(row == first for row in orders.values()))
        self.assertIsNot(first, orders[self.days[-1]])

    def test_rejects_invalid_sources_even_if_fixed(self):
        for edit in (lambda s: s.pop(self.days[-1]),
                     lambda s: s[self.days[0]].update(TIP=D(0)),
                     lambda s: s[self.days[1]].update(BIL=D(".1"), EWA=D(".9")),
                     lambda s: s[self.days[-1]].update(EWC=D(".1"))):
            orders = self.orders()
            edit(orders)
            with self.assertRaises(ValueError):
                matched_bills.build(orders, fixed=D(".3"))

    def test_rejects_invalid_reserves(self):
        for reserve in (".3", D(".19"), D("NaN"), D("1.01"), D(".3")+D("1e-25")):
            with self.assertRaises(ValueError):
                matched_bills.allocate(self.symbols, reserve)
