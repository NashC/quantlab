from decimal import Decimal as D, localcontext
import unittest

from quantlab import band_attribution, history_accounts


def ledger(events):
    value = D(10000)
    rows = []
    for day in history_accounts.sessions():
        change = D(events.get(day, "0"))
        value *= 1 + change
        rows.append(dict(date=day, net_return=str(change), wealth_usd=str(value)))
    return rows


class AttributionTests(unittest.TestCase):
    def test_relative_log_returns_include_reset_and_exclude_warmup(self):
        monthly = ledger({"2010-12-31": "1", "2011-01-03": "-0.2", "2011-02-01": "1"})
        quarterly = ledger({"2011-01-31": "0.2", "2011-03-01": "0.25", "2025-12-31": "-0.2"})
        with localcontext(prec=8):
            result = band_attribution.evaluate(monthly, quarterly)
        from quantlab import band_audit
        band_audit.timing(monthly, quarterly, result)
        with self.assertRaisesRegex(ValueError, "monthly attribution"):
            band_audit.timing(monthly, quarterly, dict(result, second="0"))
        self.assertAlmostEqual(D(result["first"]), D("1.5").ln())
        self.assertAlmostEqual(D(result["second"]), D("0.5").ln())
        self.assertAlmostEqual(D(result["third"]), D(0))
        self.assertAlmostEqual(D(result["total"]), D("0.75").ln())
        self.assertEqual(result["best"]["month"], "2011-01")
        self.assertEqual(result["worst"]["month"], "2011-02")

    def test_ties_and_tampering(self):
        rows = ledger({})
        equal = band_attribution.evaluate(rows, rows)
        self.assertEqual(equal["best"], equal["worst"])
        self.assertEqual(equal["best"]["month"], "2011-01")
        with self.assertRaisesRegex(ValueError, "complete"):
            band_attribution.evaluate(rows, rows[:-1])
        rows[-1]["net_return"] = "0.01"
        with self.assertRaisesRegex(ValueError, "net balance"):
            band_attribution.evaluate(rows, rows)
