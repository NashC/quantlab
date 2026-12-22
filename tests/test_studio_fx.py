from datetime import timedelta
from decimal import Decimal as D
from unittest import TestCase
from unittest.mock import patch

from quantlab import studio_fx as fx


class TranslationTests(TestCase):
    def test_holiday_and_conversion(self):
        account = fx.rehearse({"2024-12-31":10000}, fee_bp=0, conversion_bp=10)
        self.assertFalse(account["performance_enabled"])
        self.assertFalse(account["research_authorized"])
        self.assertEqual(account["paid_usd"], "7007")
        rows = {r["day"]:r for r in account["rows"]}
        self.assertEqual(len(rows),252)
        self.assertNotIn("2025-07-01",rows)
        self.assertEqual(rows["2025-07-02"]["fx_pnl_usd"], "500")
        self.assertEqual(rows["2025-12-24"]["close_utc"], "2025-12-24T18:00:00+00:00")
        self.assertEqual(rows["2025-12-31"]["cumulative_pnl_usd"], "493")
        self.assertEqual(sum(D(r["conversion_fee_usd"]) for r in rows.values()),7)

    def test_cost_and_currency_interaction(self):
        row = next(r for r in fx.rehearse({"2025-06-30":10000}, 100, 0)["rows"]
                   if r["day"] == "2025-07-02")
        self.assertEqual(D(row["fx_pnl_usd"]),500)
        self.assertAlmostEqual(D(row["mark_usd"]), D(7500)/D("1.01"), places=20)
        self.assertAlmostEqual(D(row["local_pnl_usd"]), -D(75)/D("1.01"), places=20)

    def test_bad_quotes_block_translation(self):
        closes = fx._closes()
        day = "2025-12-24"
        t = closes[day]
        for fields in [dict(available=t+timedelta(seconds=1)), dict(observed=t-timedelta(hours=2)),
                       dict(available=t-timedelta(minutes=30)), dict(available=t.replace(tzinfo=None)),
                       dict(usd_per_cad="0"), dict(usd_per_cad=True), dict(usd_per_cad="1/0"),
                       dict(usd_per_cad="1e20"),dict(usd_per_cad=0.7)]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                fx._quote(dict(fx._fixture(closes)[day], **fields),t)
        quotes = fx._fixture(closes)
        quotes["2025-07-01"] = quotes.pop(day)
        with patch.object(fx,"_fixture",return_value=quotes), self.assertRaisesRegex(ValueError,"calendar"):
            fx.rehearse({})
        for fee in [True,-1,10000]:
            with self.assertRaises(ValueError):
                fx.rehearse({},conversion_bp=fee)
