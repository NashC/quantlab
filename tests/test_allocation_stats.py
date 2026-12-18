"""Synthetic P25.3 ledger reconciliation and matched risk measures."""

from copy import deepcopy
from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext
import json
import unittest
from unittest.mock import patch

from quantlab import allocation_grid, allocation_stats, forecast_model, strategy_walk, transfer_evidence
from test_strategy_walk import fixture


class AllocationStatsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = [d for d in strategy_walk.sessions() if "2016-09-01" <= d <= "2017-03-03"]
        cls.enterClassContext(patch.object(strategy_walk, "sessions", return_value=days))
        cls.panel = fixture(days)
        cls.panel["QQQ"] = cls.panel.pop("SPY")
        slots = strategy_walk.schedule(days, "volatility")
        cls.predictions = forecast_model.predict(cls.panel, slots, symbol="QQQ")
        cls.dates = days[days.index(slots[0]["fill_date"]):]
        cls.ledgers = cls.accounts("0")

    @classmethod
    def accounts(cls, slip):
        return allocation_grid.evaluate(cls.panel, "QQQ", cls.predictions, slip)

    def evaluate(self, ledgers, slip="0"):
        return allocation_stats.evaluate(self.panel, "QQQ", self.predictions, slip, ledgers)

    def test_account_parity_and_known_loss_at_both_costs(self):
        for slip, ledgers in (("0", self.ledgers), ("10", self.accounts("10"))):
            with localcontext(prec=6, rounding=ROUND_DOWN):
                result = self.evaluate(ledgers, slip)
            self.assertEqual(json.loads(json.dumps(result)), result)
            self.assertEqual(result.keys(), ledgers.keys())
            with localcontext(prec=80):
                for key in ("baseline", "ewma", "passive"):
                    old = transfer_evidence._account("QQQ", key, slip, ledgers[key], self.dates)
                    self.assertEqual(result[key]["ledger_sha256"], old["ledger_sha256"])
                    for field, value in old["summary"].items():
                        if field not in ("start", "through"):
                            self.assertEqual(result[key][field], value)

            entry = D(10000) / (1 + (5 + D(slip)) / 10000)
            bills = result["fixed_0"]
            self.assertEqual(D(bills["volatility"]), 0)
            self.assertEqual(D(bills["mean_weight"]), 0)
            self.assertAlmostEqual(D(bills["cost_usd"]), 10000 - entry)
            self.assertEqual(bills["peak"], "initial_cash")
            self.assertEqual(bills["trough"], "2017-01-03")
            self.assertIsNone(bills["recovery"])

            # One -40% portfolio return in n intervals, with all other returns zero.
            passive = result["passive"]
            ratio = entry * D(".6") / 10000
            sigma = D(".4") * (D(252) / (len(self.dates) - 1)).sqrt()
            elapsed = (date(2017, 3, 3) - date(2017, 1, 3)).days
            self.assertAlmostEqual(D(passive["volatility"]), sigma)
            self.assertAlmostEqual(D(passive["cagr"]), ratio ** (D("365.25") / elapsed) - 1)
            self.assertAlmostEqual(D(passive["max_drawdown"]), 1 - ratio)
            self.assertEqual(passive["trough"], "2017-02-01")
            self.assertLess(D(result["fixed_80"]["ending_wealth_usd"]), D(passive["ending_wealth_usd"]))

    def test_peak_ties_recovery_and_flat_path(self):
        days = [date(2017, 1, d) for d in (3, 4, 5, 6)]
        rows = [dict(wealth_usd="10000", net_return="0") for _ in days]
        fields = ("peak", "trough", "recovery")
        flat = allocation_stats._risk(days, rows)
        self.assertTrue(all(flat[f] is None for f in fields))
        rows[2].update(wealth_usd="8000", net_return="-0.2")
        rows[3]["net_return"] = "0.25"
        loss = allocation_stats._risk(days, rows)
        self.assertEqual([loss[f] for f in fields], ["2017-01-04", "2017-01-05", "2017-01-06"])

    def test_wrong_targets_dates_and_costs_rejected(self):
        for key in self.ledgers:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.evaluate(dict(self.ledgers, **{key: self.ledgers[key][:-1]}))
        missing = self.ledgers.copy()
        del missing["fixed_40"]
        with self.assertRaises(ValueError):
            self.evaluate(missing)
        with self.assertRaises(ValueError):
            self.evaluate(dict(self.ledgers, fixed_80=self.ledgers["passive"]))
        with self.assertRaises(ValueError):
            self.evaluate(dict(self.ledgers, fixed_10=self.ledgers["fixed_20"]))
        for slip in ("10", "5"):
            with self.assertRaises(ValueError):
                self.evaluate(self.ledgers, slip)
        changed = [dict(self.predictions[0], ewma_weight="0.1"), *self.predictions[1:]]
        with self.assertRaises(ValueError):
            allocation_stats.evaluate(self.panel, "QQQ", changed, "0", self.ledgers)

    def test_raw_terms_sleeves_and_cost_split_reconciled(self):
        panel = deepcopy(self.panel)
        panel["BIL"][-1]["cash"] = "1"
        with self.assertRaises(ValueError):
            allocation_stats.evaluate(panel, "QQQ", self.predictions, "0", self.ledgers)
        for symbol in ("QQQ", "BIL"):
            rows = deepcopy(self.ledgers["baseline"])
            rows[-1]["sleeves"][symbol]["after_usd"] = "1"
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                self.evaluate(dict(self.ledgers, baseline=rows))
        rows = deepcopy(self.ledgers["baseline"])
        rows[0].update(fees_usd="0", slippage_usd=rows[0]["cost_usd"])
        with self.assertRaises(ValueError):
            self.evaluate(dict(self.ledgers, baseline=rows))
