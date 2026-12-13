"""Walk-forward plumbing on the dashboard's invented prices."""

import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.research_demo import run_demo


class ResearchDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = synthetic_dataset()
        cls.result = run_demo(cls.dataset)

    def test_distinct_windows_and_manual_buy_and_hold_reconciliation(self):
        report = self.result
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["entry"], date(2024, 1, 2))
        inference = report["inference"]
        self.assertEqual(inference["first"], "2024-01-03")
        self.assertEqual(inference["sessions"], 251)
        self.assertEqual([row["parameter"] for row in inference["trials"]], [0, .5, 1])
        self.assertEqual(inference["settings"]["family_size"], 3)
        prices = {(b.symbol, b.session): b.adjusted_close for b in self.dataset.bars}
        sessions = sorted({d for _, d in prices if report["entry"] <= d <= report["through"]})
        means = {}
        for k, scenario in report["scenarios"].items():
            self.assertEqual(scenario["last_session"], date(2023, 12, 29))
            self.assertEqual(scenario["horizon_sessions"], len(sessions) - 1)
            self.assertEqual(scenario["policy"], "buy_and_hold_zero_fees")
            weights = scenario["weights"]
            self.assertEqual(sum(weights.values()), 1)
            self.assertLessEqual(max(weights.values()), D(".6"))
            wealth = [sum(w * prices[s, d] / prices[s, sessions[0]] for s, w in weights.items())
                      for d in sessions]
            self.assertAlmostEqual(wealth[-1], report["observed"][k]["terminal_wealth_multiple"], places=24)
            means[k] = sum(b / a - 1 for a, b in zip(wealth, wealth[1:])) / (len(wealth) - 1)
        for row in inference["trials"]:
            expected = float(means[str(row["parameter"])] - means["equal_weight"])
            self.assertAlmostEqual(expected, row["mean_daily_excess"], places=15)

    def test_last_close_changes_observations_but_no_fitted_weights_or_scenarios(self):
        bars = tuple(replace(b, adjusted_close=b.adjusted_close * 2)
                     if b.session == self.result["through"] and b.symbol == "SPY" else b
                     for b in self.dataset.bars)
        key = digest(json_bytes(bars))
        data = ValidatedDataset(replace(self.dataset.manifest, snapshot_sha256=key, normalized_sha256=key), bars)
        revised = run_demo(data)
        for k, original in self.result["scenarios"].items():
            self.assertEqual(original | dict(snapshot_sha256=key), revised["scenarios"][k])
            self.assertNotEqual(self.result["observed"][k], revised["observed"][k])
        self.assertNotEqual(self.result["inference"]["input_sha256"], revised["inference"]["input_sha256"])

    def test_market_data_stays_ineligible(self):
        market = replace(self.dataset, manifest=replace(self.dataset.manifest, data_kind=DataKind.MARKET))
        with self.assertRaisesRegex(ValueError, "synthetic"):
            run_demo(market)
