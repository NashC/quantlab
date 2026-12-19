from decimal import Decimal as D
import unittest

from quantlab import band_orders, history_accounts


class BandOrdersTests(unittest.TestCase):
    def setUp(self):
        self.days = history_accounts.sessions()
        self.fills = [d for i, d in enumerate(self.days) if i == 0 or d[:7] != self.days[i-1][:7]]
        self.panel = {k: [dict(date=d, total_index="100") for d in self.days]
                      for k in "BIL AAA BBB CCC DDD EEE FFF GGG HHH III".split()}
        self.orders = {d: dict(dict.fromkeys(self.panel, D(0)), BIL=D(".5"), AAA=D(".5"))
                       for d in self.fills}

    def test_skips_retain_actual_holdings_and_equality_resets(self):
        for d, weight in zip(self.fills[1:], (".54", ".55", ".51")):
            self.orders[d].update(AAA=D(weight), BIL=1-D(weight))
        self.assertEqual(band_orders.build(self.panel, self.orders, 5),
                         {self.fills[i] for i in (0, 2, 4)})
        self.assertEqual(band_orders.build(self.panel, self.orders, 0), set(self.fills))
        self.assertEqual(band_orders.build(self.panel, self.orders, 10), {self.fills[0]})

    def test_fill_change_affects_only_later_decisions(self):
        for row in self.panel["AAA"]:
            if row["date"] >= self.fills[1]:
                row["total_index"] = "150"
        self.assertEqual(band_orders.build(self.panel, self.orders, 10), {self.fills[0], self.fills[2]})
        self.assertEqual(band_orders.build(self.panel, self.orders, 20), {self.fills[0]})

    def test_invalid_inputs(self):
        for band in (False, 5.0, -1, 25):
            with self.assertRaises(ValueError):
                band_orders.build(self.panel, self.orders, band)
        self.panel["AAA"][1]["total_index"] = "0"
        with self.assertRaisesRegex(ValueError, "price"):
            band_orders.build(self.panel, self.orders, 5)
        self.panel["AAA"].pop()
        with self.assertRaisesRegex(ValueError, "calendar"):
            band_orders.build(self.panel, self.orders, 5)
        self.orders[self.fills[1]]["AAA"] = D(".6")
        with self.assertRaisesRegex(ValueError, "sum"):
            band_orders.build(self.panel, self.orders, 5)
