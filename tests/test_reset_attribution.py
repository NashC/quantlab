from decimal import Decimal as D, localcontext
import math
import unittest

from quantlab import history_accounts, reset_attribution


def ledger(events):
    rows = []
    value = D(10000)
    for day in history_accounts.sessions():
        gross, rate = map(D, events.get(day, ("0", "0")))
        before = value * (1 + gross)
        cost = rate * before
        net = (before - cost) / value - 1
        value = before - cost
        rows.append(dict(date=day, gross_return=str(gross), net_return=str(net),
                         wealth_before_costs_usd=str(before), cost_usd=str(cost), wealth_usd=str(value)))
    return rows


class ResetAttributionTests(unittest.TestCase):
    def test_net_gross_and_cost_include_first_and_last_scored_sessions(self):
        a = ledger({"2010-12-31": ("1", "0"), "2011-01-03": (".10", ".01"),
                    "2025-12-31": ("-.2", "0")})
        b = ledger({"2011-01-31": ("0", ".02"), "2011-02-01": (".05", "0")})
        with localcontext(prec=8):
            result = reset_attribution.compare(a, b)
        self.assertEqual(len(result["monthly"]), 180)
        self.assertEqual(result["best_month"], "2011-01")
        self.assertEqual(result["worst_month"], "2025-12")
        self.assertAlmostEqual(float(result["monthly"]["2011-01"]), 10000*math.log(1.10*.99/.98))
        gross, fee = 1.1*.8/1.05, .99/.98
        for name, factor in (("net",gross*fee), ("gross",gross), ("cost",fee)):
            self.assertAlmostEqual(float(result[name+"_log_bp"]), 10000*math.log(factor))

    def test_equal_and_tampered(self):
        rows = ledger({})
        result = reset_attribution.compare(rows, rows)
        self.assertEqual(result["best_month"], "2011-01")
        self.assertEqual(result["worst_month"], "2011-01")
        self.assertEqual(D(result["net_log_bp"]), 0)
        with self.assertRaises(ValueError):
            reset_attribution.compare(rows[:-1], rows)
        for field in ("date", "gross_return", "net_return", "cost_usd", "wealth_usd"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                reset_attribution.compare([dict(rows[0], **{field:"0.1"}), *rows[1:]], rows)
