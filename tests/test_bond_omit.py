from decimal import Decimal as D
import unittest

from quantlab import bond_omit, dynamic_walk, explore_matched


class BondOmissionTests(unittest.TestCase):
    def setUp(self):
        self.days = dynamic_walk.sessions()
        self.signals = {k: [dict(date=d, total_index="100") for d in self.days]
                        for k in (*bond_omit.FUNDS, "BIL")}
        self.fills = [slot["fill_date"] for slot in dynamic_walk.schedule(self.days)]

    def test_tied_ranks_promote_fifth_and_resize_equal_sleeve(self):
        orders = bond_omit.build(self.signals, "AGG")
        self.assertEqual(list(orders), self.fills)
        # Tied funds fail the absolute filter. The equal sleeve contributes
        # 10% / 4 to each fund and two sleeves give each winner 20% / 4.
        expected = {k: D(".125") if k in ("BIV", "BSV", "HYG", "LQD") else D(".025")
                    for k in bond_omit.FUNDS if k != "AGG"}
        expected["BIL"] = D(".4")
        for target in orders.values():
            self.assertEqual(target, expected)
        self.assertIn("AGG", self.signals)

    def test_omitted_prices_do_not_affect_signals_and_fill_close_is_excluded(self):
        i = self.days.index(self.fills[0])
        self.signals["AGG"][i-1]["total_index"] = "1000"
        self.signals["TLT"][i-127]["total_index"] = "50"
        self.signals["TIP"][i]["total_index"] = "200"
        row = bond_omit.build(self.signals, "AGG")[self.fills[0]]
        self.assertEqual(row["TLT"], D(".175"))
        self.assertEqual(row["TIP"], D(".025"))
        self.assertEqual(row["LQD"], D(".025"))
        self.assertEqual(row["BIL"], D(".35"))

    def test_scope_and_default_size_guards(self):
        for omit in ("BIL", "SPY", None):
            with self.assertRaises(ValueError):
                bond_omit.build(self.signals, omit)
        self.signals.pop("AGG")
        with self.assertRaises(ValueError):
            bond_omit.build(self.signals, "TLT")
        with self.assertRaises(ValueError):
            explore_matched.transfer(self.signals)
