import unittest
from decimal import Decimal as D

from quantlab import dynamic_walk, matched_risk


class MatchedRiskTests(unittest.TestCase):
    def setUp(self):
        days = dynamic_walk.sessions()
        self.fills = [s["fill_date"] for s in dynamic_walk.schedule(days)]
        self.first = self.fills[0]
        self.i = days.index(self.first)
        symbols = "AAA BBB CCC DDD EEE FFF GGG HHH III BIL".split()
        self.panel = {k: [dict(date=d, total_index="100") for d in days] for k in symbols}
        weights = dict(dict.fromkeys(symbols, D(0)), AAA=D(".5"), BIL=D(".5"))
        self.orders = {day: weights.copy() for day in self.fills}

    def test_excess_volatility_and_information_boundary(self):
        # Last completed day earns 1% on bills, 2% on AAA and 3.125%
        # elsewhere. Mix excess is 0.5%, equal excess 2%, ratio 1/4.
        for k, rows in self.panel.items():
            rows[self.i-1]["total_index"] = {"BIL": "101", "AAA": "102"}.get(k, "103.125")
        self.panel["AAA"][self.i-65]["total_index"] = "25"
        self.panel["AAA"][self.i]["total_index"] = "300"
        self.panel["AAA"][self.i+1]["total_index"] = "500"
        result, stats = matched_risk.build(self.panel, self.orders)
        self.assertEqual(stats["fills"], 216)
        self.assertEqual(result[self.first]["BIL"], D(".75"))
        self.assertEqual(list(result), self.fills)
        for row in result.values():
            self.assertEqual(sum(row.values()), 1)
            self.assertGreaterEqual(row["BIL"], D(".2"))
            self.assertTrue(all(x.as_tuple().exponent >= -24 for x in row.values()))

    def test_cap_and_zero_denominator(self):
        self.panel["AAA"][self.i-1]["total_index"] = "102"
        result, stats = matched_risk.build(self.panel, self.orders)
        self.assertEqual(result[self.first]["BIL"], D(".2"))
        self.assertGreater(stats["capped"], 0)
        self.assertEqual(result[self.fills[-1]]["BIL"], 1)
        self.assertGreater(stats["flat"], 0)
        self.panel["BBB"][self.i-1]["total_index"] = "98"
        result, stats = matched_risk.build(self.panel, self.orders)
        self.assertEqual(result[self.first]["BIL"], D(".2"))

    def test_exact_limit_does_not_count_as_capped(self):
        for target in self.orders.values():
            target.update(AAA=D(".8"), BIL=D(".2"))
        for symbol, rows in self.panel.items():
            if symbol != "BIL":
                for i, row in enumerate(rows):
                    row["total_index"] = str(100 + i % 11)
        result, stats = matched_risk.build(self.panel, self.orders)
        self.assertEqual(stats["capped"], 0)
        self.assertTrue(all(row["BIL"] == D(".2") for row in result.values()))

    def test_invalid_panel(self):
        for value in ("NaN", "0", "-2", "bad"):
            self.panel["AAA"][0]["total_index"] = value
            with self.assertRaises(ValueError):
                matched_risk.build(self.panel, self.orders)
        self.panel["AAA"].pop(0)
        with self.assertRaises(ValueError):
            matched_risk.build(self.panel, self.orders)
        del self.panel["AAA"]
        with self.assertRaises(ValueError):
            matched_risk.build(self.panel, self.orders)
