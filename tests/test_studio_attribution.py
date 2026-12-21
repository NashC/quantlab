from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_attribution as attribution


class AttributionTests(TestCase):
    def study(self, fee=0, move=True):
        spec = dict(schema=1, symbols=["AAA", "BBB"], equities=[], frequency="quarterly",
                    lookback=252, top_n=2, equity_cap_pct=100, fee_bp=fee,
                    start_year=2024, end_year=2024)
        dates = rotation_dates.sessions(spec)
        start = dates.index(rotation_dates.entry(spec))
        panel = {}
        for symbol in ("AAA", "BBB", "BIL"):
            rows = panel[symbol] = []
            previous = 100
            for i, day in enumerate(dates):
                price = 100
                if move and (i == start + 1 or (move == "switch" and day >= "2024-03-28")):
                    price = {"AAA": 50, "BBB": 125, "BIL": 100}[symbol]
                rows.append(dict(date=day, close=str(price), total_index=str(D(price)/100),
                                 cash="0" if i else None, split="1" if i else None,
                                 total_return=str(D(price)/previous-1) if i else None))
                previous = price
        result = rotation_report.evaluate(dict(spec=spec, entry=dates[start], through=dates[-1]), panel, [])
        return panel, spec, result

    def test_known_loss_and_negative_variance_offset(self):
        panel, spec, result = self.study()
        data = attribution.analyze(panel, spec, result)
        self.assertEqual([data["peak"], data["trough"], data["recovered"]], result["days"][:3])
        self.assertEqual(D(data["max_drawdown"]), D(".125"))
        for symbol, loss, share in (("AAA", -2500, 2), ("BBB", 1250, -1), ("BIL", 0, 0)):
            f = data["funds"][symbol]
            self.assertEqual(D(f["drawdown_net_usd"]), loss)
            self.assertEqual(D(f["net_usd"]), 0)
            self.assertAlmostEqual(D(f["variance_share"]), share)
        self.assertIn("−$2,500.00", data["html"])
        result["accounts"]["strategy"]["wealth"][1] = "10000"
        with self.assertRaisesRegex(ValueError, "ledger"):
            attribution.analyze(panel, spec, result)

    def test_fee_only_loss_at_entry_and_no_recovery(self):
        data = attribution.analyze(*self.study(5, False))
        self.assertIsNone(data["peak"])
        self.assertIsNone(data["recovered"])
        self.assertEqual(data["trough"], data["start"])
        expected = D(10000)/D("1.0005")
        self.assertAlmostEqual(D(data["ending_wealth_usd"]), expected)
        for symbol in ("AAA", "BBB"):
            f = data["funds"][symbol]
            self.assertAlmostEqual(D(f["cost_usd"]), (10000-expected)/2)
            self.assertAlmostEqual(D(f["variance_share"]), D(".5"))

    def test_trades_are_not_performance(self):
        panel, spec, result = self.study(5, "switch")
        data = attribution.analyze(panel, spec, result)
        funds = data["funds"]
        invested = D(10000)/D("1.0005")
        self.assertAlmostEqual(D(funds["AAA"]["gross_usd"]), -invested/4)
        self.assertAlmostEqual(D(funds["BBB"]["gross_usd"]), invested/8)
        self.assertGreater(D(data["cost_usd"]), 10000 - invested)
        self.assertAlmostEqual(sum(D(f["net_usd"]) for f in funds.values()),
                               D(data["ending_wealth_usd"]) - 10000)
        self.assertAlmostEqual(sum(D(f["variance_share"]) for f in funds.values()), 1)
        result["accounts"]["strategy"]["summary"]["cost_usd"] = "0"
        with self.assertRaisesRegex(ValueError, "summary"):
            attribution.analyze(panel, spec, result)

    def test_flat_account_has_no_risk_share(self):
        data = attribution.analyze(*self.study(0, False))
        self.assertIsNone(data["trough"])
        self.assertIsNone(data["funds"]["AAA"]["variance_share"])
        self.assertIn("No drawdown.", data["html"])
