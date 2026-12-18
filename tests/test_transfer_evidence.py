"""Synthetic P24 evidence against P22 accounting and corrected P23 diagnostics."""

import json
import unittest
from copy import deepcopy
from decimal import Decimal as D, localcontext
from unittest.mock import patch

from quantlab import diagnostic_concentration, diagnostic_uncertainty, explore_forecast, strategy_walk
from quantlab import transfer_audit, transfer_evidence, transfer_forecast, transfer_portfolio
from quantlab.codec import digest, json_bytes
from test_robust_cases import panel


class TransferEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = panel()
        slots = strategy_walk.schedule(strategy_walk.sessions(), "volatility")
        forecasts = transfer_forecast.evaluate(data, "SPY", slots)
        cls.data, cls.model = data, forecasts
        cls.accuracy = forecasts["accuracy"]
        cls.ledgers = transfer_portfolio.evaluate(data, "SPY", forecasts["predictions"])
        with localcontext(prec=7), patch.object(diagnostic_uncertainty, "evaluate",
                                                wraps=diagnostic_uncertainty.evaluate) as bootstrap:
            cls.result = transfer_evidence.evaluate("SPY", cls.accuracy, cls.ledgers)
            cls.calls = bootstrap.call_args_list

    def test_p22_review_and_six_accounts_include_entry_exclude_terminal_weight(self):
        self.assertEqual(json.loads(json.dumps(self.result)), self.result)
        accounts = self.result["accounts"]
        self.assertEqual(accounts[0]["ledger_sha256"],
                         "b49328ed258e54ba629f8e8c6093de5ab33eafe55d0a6e295377c2d218601fe9")
        expected = []
        for slip in ("0", "10"):
            for key in ("baseline", "ewma", "passive"):
                rows = self.ledgers[key, slip]
                with localcontext(prec=50):
                    summary = strategy_walk._summary(rows, None)
                summary["mean_weight"] = summary.pop("mean_spy_weight")
                expected.append(dict(key=key, fee_bp="5", slippage_bp=slip, summary=summary,
                                     ledger_sha256=digest(json_bytes(rows))))
        self.assertEqual(accounts, expected)
        self.assertEqual(self.result["review"], explore_forecast._review(self.accuracy, expected))

    def test_full_accuracy_and_corrected_monthly_growth_at_both_costs(self):
        self.assertEqual(self.result["mae"]["observations"], 107)
        self.assertEqual([c.kwargs for c in self.calls], [
            dict(metric="mae"), *[dict(metric="growth", growth_tolerance=D("1e-40"))] * 2])
        for slip, pair in zip(("0", "10"), self.result["pairs"], strict=True):
            self.assertEqual(pair["cost_bp"], 5 + int(slip))
            self.assertEqual(pair["growth"]["observations"], 108)
            self.assertEqual(pair["concentration"], diagnostic_concentration.evaluate(
                self.ledgers["baseline", slip], self.ledgers["ewma", slip]))
            self.assertGreater(pair["concentration"]["tied_months"], 0)

    def test_same_economics_preserve_named_sleeve_in_hash(self):
        rows = [dict(row, sleeves={"GLD": row["sleeves"]["SPY"], "BIL": row["sleeves"]["BIL"]})
                for row in self.ledgers["baseline", "0"]]
        with localcontext(prec=80):
            renamed = transfer_evidence._account("GLD", "baseline", "0", rows, [r["date"] for r in rows])
        original = self.result["accounts"][0]
        self.assertEqual(renamed["summary"], original["summary"])
        self.assertNotEqual(renamed["ledger_sha256"], original["ledger_sha256"])
        self.assertEqual(renamed["ledger_sha256"], digest(json_bytes(rows)))

    def test_missing_sessions_wrong_sleeve_and_damaged_marks_blocked(self):
        run = transfer_evidence.evaluate
        with self.assertRaisesRegex(ValueError, "six transfer"):
            run("SPY", self.accuracy, {})
        with self.assertRaisesRegex(ValueError, "holdings"):
            run("EFA", self.accuracy, self.ledgers)
        rows = self.ledgers["baseline", "0"]
        with patch.dict(self.ledgers, {("baseline", "0"): rows[:-1]}), self.assertRaisesRegex(ValueError, "dates"):
            run("SPY", self.accuracy, self.ledgers)
        for field in ("net_return", "drawdown", "cost_usd", "turnover"):
            with self.subTest(field=field), patch.dict(rows[0], {field: "0"}), self.assertRaises(ValueError):
                run("SPY", self.accuracy, self.ledgers)

    def test_direct_account_solver_handles_buys_sales_and_zero_trade(self):
        rate = D("0.0015")
        for a, b, weight in ((30, 70, "0.8"), (90, 10, "0.3"), (60, 40, "0.6"),
                             (100, 0, "0"), (0, 100, "1")):
            w = D(weight)
            net = transfer_audit._net(D(a), D(b), w, rate)
            traded = abs(w * net - a) + abs((1 - w) * net - b)
            self.assertAlmostEqual(net + rate * traded, a + b, places=22)

    def test_review_uses_raw_actions_and_original_method_assignment(self):
        def verify():
            transfer_audit.verify(self.data, "SPY", self.model, self.result, self.ledgers)
        verify()
        with patch.dict(self.ledgers, {("baseline", "0"): self.ledgers["passive", "0"]}):
            with self.assertRaises(ValueError):
                verify()
        with patch.dict(self.data["SPY"][-1], cash="1"):
            with self.assertRaisesRegex(ValueError, "two-fund"):
                verify()
        with patch.dict(self.model["accuracy"]["windows"][1], next_fill_date="2099-01-01"):
            with self.assertRaisesRegex(ValueError, "scoring window"):
                verify()
        review = self.result["review"]
        with patch.dict(review, all_passed=not review["all_passed"]):
            with self.assertRaisesRegex(ValueError, "screen"):
                verify()

    def test_independent_net_return_audit_rejects_changed_diagnostics(self):
        paths = {k: self.ledgers[k, "0"] for k in ("baseline", "ewma")}
        summaries = {a["key"]: a["summary"] for a in self.result["accounts"][:2]}
        for field in ("months", "drawdowns", "positive_months", "without_top3"):
            changed = deepcopy(self.result["pairs"][0]["concentration"])
            if field == "months":
                changed[field][0]["log_relative"] = "0.50"
                changed[field][1]["log_relative"] = "-0.50"
            elif field == "drawdowns":
                changed[field][0]["ewma_return"] = "1"
            else:
                changed[field] = 999
            with self.subTest(field=field), localcontext(prec=80), self.assertRaises(ValueError):
                transfer_evidence._audit(changed, paths, summaries)
