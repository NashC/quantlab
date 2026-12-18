"""Monthly fixed weights, P24 parity and validation on synthetic prices."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import allocation_grid, forecast_model, strategy_walk, transfer_portfolio
from quantlab.codec import digest, json_bytes
from test_strategy_walk import fixture


class AllocationGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = [d for d in strategy_walk.sessions() if "2016-09-01" <= d <= "2017-03-03"]
        cls.enterClassContext(patch.object(strategy_walk, "sessions", return_value=days))
        cls.panel = fixture(days)
        cls.slots = strategy_walk.schedule(days, "volatility")
        cls.predictions = forecast_model.predict(cls.panel, cls.slots)

    def test_reproduce_p24_without_new_forecasts(self):
        original = transfer_portfolio.evaluate(self.panel, "SPY", self.predictions)
        with patch.object(forecast_model, "predict", side_effect=AssertionError), localcontext(prec=1, rounding=ROUND_DOWN):
            for slip in ("0", "10"):
                ledgers = allocation_grid.evaluate(self.panel, "SPY", self.predictions, slip)
                for key in ("baseline", "ewma", "passive"):
                    self.assertEqual(digest(json_bytes(ledgers[key])), digest(json_bytes(original[key, slip])))

    def test_fixed_weights_trade_after_the_close_return(self):
        weights = tuple(range(0, 81, 10))
        self.assertEqual(allocation_grid.WEIGHTS, weights)
        for symbol, slip in (("QQQ", "0"), ("GLD", "10"), ("EFA", "0")):
            panel = {symbol: self.panel["SPY"], "BIL": self.panel["BIL"]}
            ledgers = allocation_grid.evaluate(panel, symbol, self.predictions, slip)
            self.assertEqual(set(ledgers), {"baseline", "ewma", "passive"} | {f"fixed_{p}" for p in weights})
            for pct in weights:
                with self.subTest(symbol=symbol, pct=pct):
                    target = D(pct) / 100
                    rows = ledgers[f"fixed_{pct}"]
                    self.assertTrue(all(set(r["sleeves"]) == {symbol, "BIL"} for r in rows))
                    fills = [r for r in rows if r["action"] != "hold"]
                    self.assertEqual([r["date"] for r in fills], ["2017-01-03", "2017-02-01", "2017-03-01"])
                    self.assertEqual(rows[-1]["action"], "hold")
                    for row in fills:
                        self.assertAlmostEqual(D(row["sleeves"][symbol]["weight"]), target, places=40)
                        self.assertAlmostEqual(D(row["sleeves"]["BIL"]["weight"]), 1 - target, places=40)
                        traded = D(row["traded_usd"])
                        self.assertAlmostEqual(D(row["fees_usd"]), traded * 5 / 10000, places=22)
                        self.assertAlmostEqual(D(row["slippage_usd"]), traded * D(slip) / 10000, places=22)
                    self.assertGreater(D(fills[0]["traded_usd"]), 0)
                    self.assertAlmostEqual(D(fills[1]["gross_return"]), -target / 2, places=40)
                    self.assertEqual(D(fills[1]["traded_usd"]) > 0, bool(pct))
            bills = ledgers["fixed_0"]
            self.assertTrue(all(D(r["sleeves"][symbol]["after_usd"]) == 0 for r in bills))
            self.assertTrue(all(D(r["cost_usd"]) == 0 for r in bills[1:]))
            passive = ledgers["passive"]
            self.assertTrue(all(r["action"] == "hold" for r in passive[1:]))
            self.assertAlmostEqual(D(passive[-1]["sleeves"][symbol]["weight"]), D(2) / 3)

    def test_reject_wrong_cost_panel_or_orders(self):
        for slip in ("5", "15", "0.0", 0, 10, None):
            with self.subTest(slip=slip), self.assertRaises(ValueError):
                allocation_grid.evaluate(self.panel, "SPY", self.predictions, slip)
        for symbol, panel in (("GLD", self.panel), ("IEF", {"IEF": self.panel["SPY"], "BIL": self.panel["BIL"]}),
                              ("SPY", dict(self.panel, QQQ=[])), ("SPY", dict(self.panel, BIL=self.panel["BIL"][1:]))):
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                allocation_grid.evaluate(panel, symbol, self.predictions, "0")
        for stream in (self.predictions[:-1], self.predictions[::-1], self.predictions[:1] * len(self.slots)):
            with self.assertRaises(ValueError):
                allocation_grid.evaluate(self.panel, "SPY", stream, "0")
        for key, value in (("window_start", ""), ("signal_date", "2017-01-03"), ("fill_date", "2017-01-04"),
                           ("baseline_weight", "0.8"), ("ewma_weight", "0.9"), ("ewma_weight", "NaN"),
                           ("baseline_vol", "-1")):
            stream = [dict(self.predictions[0], **{key: value}), *self.predictions[1:]]
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                allocation_grid.evaluate(self.panel, "SPY", stream, "0")
