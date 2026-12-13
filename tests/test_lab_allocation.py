"""Check the optimizer's complete serialized grid against direct sample calculations."""

import json
import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from itertools import pairwise, product
from math import sqrt
from statistics import covariance

from quantlab.codec import json_bytes
from quantlab.contracts import DataKind
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.dashboard.lab_allocation import build


class LabAllocationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic_dataset()
        cls.view = json.loads(json_bytes(build(cls.data)))

    def test_grid_and_training_window(self):
        view = self.view
        self.assertEqual(view["snapshot_sha256"], self.data.manifest.snapshot_sha256)
        self.assertEqual((view["first_session"], view["last_session"]), ("2022-01-03", "2023-12-29"))
        self.assertEqual(view["symbols"], ["SPY", "IEF", "BIL"])
        self.assertEqual(len(view["cases"]), 18)
        for lo, hi, shrink in product(view["floors"], view["caps"], view["shrinkages"]):
            case = view["cases"][f"{lo}/{hi}/{shrink}"]
            self.assertEqual(set(case), {"risk_parity", "minimum_variance", "equal_weight"})
            for fit in case.values():
                weights = {s: Decimal(v) for s, v in fit["weights"].items()}
                self.assertEqual(sum(weights.values()), 1)
                for symbol, w in weights.items():
                    self.assertTrue(lo <= w * 100 <= hi)
                    self.assertEqual(symbol in fit["at_cap"], w * 100 == hi)
                    self.assertEqual(symbol in fit["at_floor"], w * 100 == lo)

    def test_daily_risk_and_shares_from_prices(self):
        names = self.view["symbols"]
        daily = {}
        for s in names:
            prices = [b.adjusted_close for b in self.data.bars
                      if b.symbol == s and date(2022, 1, 3) <= b.session <= date(2023, 12, 29)]
            daily[s] = [float(b / a - 1) for a, b in pairwise(prices)]
            self.assertEqual(len(daily[s]), self.view["observations"])
        sample = {(s, t): covariance(daily[s], daily[t]) for s, t in product(names, repeat=2)}
        for key, case in self.view["cases"].items():
            shrink = int(key.split("/")[-1]) / 100
            for fit in case.values():
                w = {s: float(v) for s, v in fit["weights"].items()}
                raw = sum(w[s] * w[t] * sample[s, t] for s, t in sample)
                self.assertAlmostEqual(fit["sample_daily_volatility"], sqrt(raw), places=12)
                self.assertAlmostEqual(fit["effective_holdings"], 1 / sum(x*x for x in w.values()))
                contributions = {
                    s: w[s] * sum(w[t] * sample[s, t] * (1 if s == t else 1 - shrink) for t in names)
                    for s in names
                }
                total = sum(contributions.values())
                self.assertAlmostEqual(fit["daily_volatility"], sqrt(total), places=12)
                for s, amount in contributions.items():
                    raw_share = w[s] * sum(w[t] * sample[s, t] for t in names) / raw
                    self.assertAlmostEqual(fit["sample_variance_shares"][s], raw_share, places=11)
                    self.assertAlmostEqual(fit["variance_shares"][s], amount / total, places=11)

    def test_limits_change_the_selected_method(self):
        capped = self.view["cases"]["0/60/50"]
        self.assertEqual(capped["risk_parity"]["at_cap"], ["BIL"])
        self.assertGreater(capped["risk_parity"]["max_share_deviation"], .3)
        free = self.view["cases"]["0/100/50"]
        self.assertLess(free["risk_parity"]["max_share_deviation"], 1e-9)
        self.assertEqual(capped["equal_weight"], free["equal_weight"])
        self.assertLess(free["minimum_variance"]["daily_volatility"], capped["minimum_variance"]["daily_volatility"])

    def test_reject_market_input(self):
        market = replace(self.data.manifest, data_kind=DataKind.MARKET)
        with self.assertRaisesRegex(ValueError, "synthetic"):
            build(replace(self.data, manifest=market))
