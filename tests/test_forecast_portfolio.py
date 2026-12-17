"""Offline P22 execution comparisons on a synthetic price path."""

import json
import unittest
from copy import deepcopy
from decimal import Decimal as D, localcontext
from unittest.mock import patch

from quantlab import forecast_portfolio, strategy_account, strategy_walk
from quantlab.codec import digest, json_bytes
from test_strategy_walk import fixture


class ForecastPortfolioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = [d for d in strategy_walk.sessions() if "2016-09-01" <= d <= "2018-01-04"]
        cls.enterClassContext(patch.object(strategy_walk, "sessions", return_value=days))
        cls.panel = fixture(days)
        plan = strategy_walk.policy("volatility", "a" * 64)
        cls.reference = strategy_walk.evaluate(cls.panel, plan)
        cls.predictions = []
        for slot, choice in zip(plan["fills"], cls.reference["decisions"], strict=True):
            # SPY halves at entry and at the February fill, then doubles at the first 2018 fill.
            sigma, weight = ("0.4", "0.25") if not cls.predictions else ("0.3", "0.333333333333")
            if slot["fill_date"] >= "2018":
                sigma, weight = "0", "0.8"
            cls.predictions.append(dict(slot, baseline_vol=choice["statistic"],
                                        baseline_weight=choice["spy_weight"], ewma_vol=sigma, ewma_weight=weight))

    def test_exact_accounts_paired_execution_and_drift(self):
        with localcontext(prec=6):
            result = forecast_portfolio.compare(self.panel, self.predictions, self.reference)
        self.assertEqual(json.loads(json.dumps(result)), result)
        rows = result["rows"]
        self.assertEqual([(r["key"], r["fee_bp"], r["slippage_bp"]) for r in rows],
                         [(k, "5", s) for s in ("0", "10") for k in ("baseline", "ewma", "passive")])
        for row, key in ((rows[0], "strategy"), (rows[2], "benchmark")):
            self.assertEqual(row["ledger_sha256"], digest(json_bytes(self.reference["ledgers"][key])))
            self.assertDictEqual(row["summary"], dict(self.reference["summary"][key],
                                                      spy_sleeve_vol=row["summary"]["spy_sleeve_vol"]))
            for part, fold in zip(row["folds"], self.reference["folds"], strict=True):
                self.assertEqual(part, dict(fold[key], spy_sleeve_vol=part["spy_sleeve_vol"]))
        orders = {p["fill_date"]: D(p["ewma_weight"]) for p in self.predictions}
        for row in (rows[1], rows[4]):
            ledger = strategy_account.ledger(self.panel, orders, slippage_bp=row["slippage_bp"])
            self.assertEqual(row["ledger_sha256"], digest(json_bytes(ledger)))
            first, second = row["folds"]
            # One nonzero daily contribution x among n intervals has sample SD |x| / sqrt(n).
            n = sum(r["date"] < "2018" for r in ledger) - 1
            self.assertAlmostEqual(D(first["spy_sleeve_vol"]), D(".125") * (D(252) / n).sqrt())
            self.assertAlmostEqual(D(second["spy_sleeve_vol"]), D(".333333333333") * D(84).sqrt())
        for ordinary, stressed in zip(rows[:3], rows[3:], strict=True):
            self.assertLess(D(stressed["summary"]["ending_wealth_usd"]), D(ordinary["summary"]["ending_wealth_usd"]))
            for key in ("mean_spy_weight", "spy_sleeve_vol"):
                self.assertAlmostEqual(D(ordinary["summary"][key]), D(stressed["summary"][key]), delta=D("1e-40"))
        for passive in (rows[2], rows[5]):
            rate = (D(5) + D(passive["slippage_bp"])) / 10000
            # Buy the two sleeves once. SPY ends back at the entry price.
            self.assertAlmostEqual(D(passive["summary"]["ending_wealth_usd"]), 10000 / (1 + rate))
            self.assertAlmostEqual(D(passive["summary"]["cost_usd"]), 10000 * rate / (1 + rate))
            self.assertEqual(D(passive["folds"][1]["cost_usd"]), 0)
            self.assertAlmostEqual(D(passive["folds"][1]["spy_sleeve_vol"]), D(2) / 3 * D(84).sqrt())

    def test_missing_or_changed_predictions(self):
        with self.assertRaisesRegex(ValueError, "Incomplete forecast"):
            forecast_portfolio.compare(self.panel, self.predictions[1:], self.reference)
        for key, value in (("fill_date", "2017-01-04"), ("window_start", None), ("signal_date", "2017-01-03"),
                           ("baseline_vol", "0"), ("baseline_weight", "0.8"), ("ewma_vol", "NaN"),
                           ("ewma_vol", "-0.4"), ("ewma_weight", 0.25), ("ewma_weight", "0.250000000001")):
            changed = [dict(self.predictions[0], **{key: value}), *self.predictions[1:]]
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                forecast_portfolio._targets(changed, self.reference["decisions"])

    def test_changed_reference_or_incomplete_panel(self):
        for account in ("strategy", "benchmark"):
            changed = deepcopy(self.reference)
            changed["ledgers"][account][2]["traded_usd"] = "1"
            with self.assertRaisesRegex(ValueError, "P19"):
                forecast_portfolio.compare(self.panel, self.predictions, changed)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            forecast_portfolio.compare(dict(self.panel, BIL=self.panel["BIL"][1:]), self.predictions, self.reference)

    def test_cost_path_cannot_change_drift_or_skip_slippage(self):
        run = strategy_account.ledger
        for field, message in (("weight", "exposure"), ("slippage_usd", "slippage"), ("date", "sessions")):
            def damaged(panel, orders, **settings):
                rows = run(panel, orders, **settings)
                if settings.get("slippage_bp") == "10":
                    if field == "weight":
                        rows[1]["sleeves"]["SPY"]["weight"] = "0"
                    else:
                        rows[0][field] = "0"
                return rows

            with patch.object(strategy_account, "ledger", damaged), self.assertRaisesRegex(ValueError, message):
                forecast_portfolio.compare(self.panel, self.predictions, self.reference)
