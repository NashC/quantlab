"""P24 account parity, symbol identity and independent execution checks."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import forecast_model, research_engine, strategy_walk, transfer_portfolio
from quantlab.codec import digest, json_bytes
from test_strategy_walk import fixture


class TransferPortfolioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = [d for d in strategy_walk.sessions() if "2016-09-01" <= d <= "2017-03-03"]
        cls.enterClassContext(patch.object(strategy_walk, "sessions", return_value=days))
        cls.panel = fixture(days)
        cls.slots = strategy_walk.schedule(days, "volatility")
        cls.forecasts = forecast_model.predict(cls.panel, cls.slots)

    def test_exact_p22_ledgers(self):
        # Synthetic fixture digests from P22 compare_ledgers at e9cbfbc.
        expected = {
            ("baseline", "0"): "57f970a7c6d85c6bc367909781afaa4310ebfa15196555c55aca18bb152bb3b7",
            ("ewma", "0"): "e43a763281e90342b9e16decc7d40c3c1f2bff21389864b40ec107ccb5994fa2",
            ("passive", "0"): "908f444e58d1fb00ae43d49942634410368734156acd8d4f086ae47ddf0b34fc",
            ("baseline", "10"): "e5a4b95328ac2e9df1b265e833e340b3f22b0423b62b563afc8e48ba9f05b862",
            ("ewma", "10"): "24ffded6416917f32c7e30234018e311329dac62f52a62497c05812f60d8bb3f",
            ("passive", "10"): "554b36ab658ae0405f2a67a8ef9ef1cdbb873fd5470bc90bbb06c7977296fdbd",
        }
        with localcontext(prec=6, rounding=ROUND_DOWN):
            ledgers = transfer_portfolio.evaluate(self.panel, "SPY", self.forecasts)
        self.assertEqual({k: digest(json_bytes(v)) for k, v in ledgers.items()}, expected)

    def test_actual_sleeves_fills_drift_and_costs(self):
        for symbol in ("QQQ", "GLD", "EFA"):
            panel = {symbol: self.panel["SPY"], "BIL": self.panel["BIL"]}
            ledgers = transfer_portfolio.evaluate(panel, symbol, self.forecasts)
            for (key, slip), rows in ledgers.items():
                with self.subTest(symbol=symbol, key=key, slip=slip):
                    self.assertTrue(all(set(r["sleeves"]) == {symbol, "BIL"} for r in rows))
                    fills = [r for r in rows if r["action"] != "hold"]
                    if key == "passive":
                        targets = {"2017-01-03": D(".8")}
                    else:
                        targets = {p["fill_date"]: D(p[key + "_weight"]) for p in self.forecasts}
                    self.assertEqual([r["date"] for r in fills], list(targets))
                    for row in fills:
                        self.assertAlmostEqual(D(row["sleeves"][symbol]["weight"]), targets[row["date"]])
                        self.assertAlmostEqual(D(row["fees_usd"]), D(row["traded_usd"]) * 5 / 10000)
                        self.assertAlmostEqual(D(row["slippage_usd"]), D(row["traded_usd"]) * D(slip) / 10000)
                    # The February close halves the ETF before any new target is executed.
                    feb = next(r for r in rows if r["date"] == "2017-02-01")
                    self.assertAlmostEqual(D(feb["gross_return"]), -targets["2017-01-03"] / 2)
                    self.assertEqual(rows[-1]["action"], "hold")

    def test_reject_wrong_instrument_dates_and_targets(self):
        for symbol in ("QQQ", "BIL", "IEF"):
            with self.assertRaises(ValueError):
                transfer_portfolio.evaluate(self.panel, symbol, self.forecasts)
        for field, value in (("signal_date", "2017-01-03"), ("fill_date", "2017-01-04"),
                             ("baseline_weight", "0.8"), ("ewma_weight", "0.8")):
            changed = [dict(self.forecasts[0], **{field: value}), *self.forecasts[1:]]
            with self.subTest(field=field), self.assertRaises(ValueError):
                transfer_portfolio.evaluate(self.panel, "SPY", changed)
        flat = {"GLD": self.panel["BIL"], "BIL": self.panel["BIL"]}
        with self.assertRaises(ValueError):
            transfer_portfolio.evaluate(flat, "GLD", self.forecasts)

    def test_independent_audit_checks_named_sleeve(self):
        panel = {"EFA": self.panel["SPY"], "BIL": self.panel["BIL"]}
        entry = research_engine._entry

        def damaged(*args):
            row = entry(*args)
            if row["action"] == "rebalance":
                row["sleeves"]["EFA"]["trade_usd"] = "0"
            return row

        with patch.object(research_engine, "_entry", damaged), self.assertRaisesRegex(ValueError, "reconciliation"):
            transfer_portfolio.evaluate(panel, "EFA", self.forecasts)
