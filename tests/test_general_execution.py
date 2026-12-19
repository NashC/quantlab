from decimal import Decimal as D
import unittest

from quantlab import chrono_select, general_execution as execution, history_accounts
from quantlab.codec import digest, json_bytes


class GeneralExecutionTests(unittest.TestCase):
    def setUp(self):
        days = history_accounts.sessions()
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
        self.panel = dict.fromkeys("BIL AAA BBB CCC DDD EEE FFF GGG HHH III".split(), flat)
        fills = [d for i,d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
        self.schedules = {}
        for name in (*chrono_select.CANDIDATES, "equal", "blend"):
            target = dict.fromkeys(self.panel, D(0))
            target["BIL"] = D(".2")
            target["AAA" if name == "blend" else "BBB"] = D(".8")
            self.schedules[name] = dict.fromkeys(fills, target)

    def test_switch_charged_with_flat_prices(self):
        result = execution.evaluate(self.panel, self.schedules)
        self.assertEqual(len(result["accounts"]), 6)
        self.assertEqual([c["winner"] for c in result["choices"]], ["relative_105"] * 15)
        expected = {day:self.schedules["blend" if day < "2011" else "relative_105"][day]
                    for day in self.schedules["blend"]}
        self.assertEqual(result["orders_sha256"], digest(json_bytes(expected)))
        # Replace 80% of holdings. Costs also require selling part of BIL.
        score = result["accounts"]["adaptive"]["periods"]["2011–2025"]
        self.assertAlmostEqual(float(score["total_return"]), -.0008 / 1.0003)

    def test_universe_and_reserve(self):
        with self.assertRaisesRegex(ValueError, "P29 universe"):
            execution.Engine(self.panel)
        with self.assertRaisesRegex(ValueError, "nine risk"):
            execution.evaluate(dict(self.panel, XYZ=[]), self.schedules)
        next(iter(self.schedules["relative_105"].values()))["BIL"] = D(".3")
        with self.assertRaisesRegex(ValueError, "20% BIL"):
            execution.evaluate(self.panel, self.schedules)
