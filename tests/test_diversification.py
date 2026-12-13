"""Hand cases for synthetic cross-asset analysis, independent of the simulator."""

import unittest
from dataclasses import replace
from decimal import Decimal as D
from math import sqrt
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.diversification import RiskSample, analyze_diversification
from quantlab.fixture import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
EQUAL = {"B": D(".5"), "A": D(".5")}


class DiversificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture, *_ = load_fixture({p.name: p.read_bytes() for p in FIXTURES.glob("accounting-*")})
        cls.templates = [b for b in cls.fixture.bars if b.symbol == "SPY"]
        cls.days = [b.session for b in cls.templates]

    def panel(self, a, b):
        bars = tuple(replace(self.templates[i], symbol=symbol, adjusted_close=D(price))
                     for i, prices in enumerate(zip(a, b, strict=True))
                     for symbol, price in zip(("A", "B"), prices, strict=True))
        sha = digest(json_bytes(bars))
        return ValidatedDataset(replace(self.fixture.manifest, normalized_sha256=sha, snapshot_sha256=sha), bars)

    def test_uncorrelated_hand_case_and_column_order(self):
        # Simple returns (+10%, -10%, 0%) and (+10%, +10%, -20%).
        data = self.panel([100, 110, 99, 99], [100, 110, 121, "96.8"])
        report = analyze_diversification(data, {"B": D(".25"), "A": D(".75")}, benchmark="A", window=3)
        self.assertEqual((report.symbols, report.weights), (("A", "B"), (D(".75"), D(".25"))))
        self.assertEqual(report.snapshot_sha256, data.manifest.snapshot_sha256)
        self.assertEqual(report.rolling[0].risk, report.full)
        risk = report.full
        self.assertEqual(risk.observations, 3)
        self.assertAlmostEqual(risk.covariance[0][0], .01)
        self.assertAlmostEqual(risk.covariance[1][1], .03)
        self.assertAlmostEqual(risk.covariance[0][1], 0)
        self.assertEqual(risk.correlation[0][1], risk.correlation[1][0])
        self.assertAlmostEqual(risk.correlation[0][1], 0)
        self.assertAlmostEqual(risk.portfolio_volatility, sqrt(.0075))
        self.assertAlmostEqual(risk.diversification_ratio, (.075 + .25 * sqrt(.03)) / sqrt(.0075))
        self.assertAlmostEqual(risk.variance_shares[0], .75)
        self.assertAlmostEqual(risk.variance_shares[1], .25)

    def test_negative_risk_share_and_perfect_hedge(self):
        a = [100, 110, 99, 99]
        # B returns half of A in the opposite direction. Portfolio return equals A / 4.
        risk = analyze_diversification(self.panel(a, [100, 95, "99.75", "99.75"]), EQUAL, benchmark="A").full
        self.assertAlmostEqual(risk.correlation[0][1], -1)
        self.assertAlmostEqual(risk.portfolio_volatility, .025)
        self.assertAlmostEqual(risk.diversification_ratio, 3)
        self.assertAlmostEqual(risk.variance_shares[0], 2)
        self.assertAlmostEqual(risk.variance_shares[1], -1)
        flat = analyze_diversification(self.panel(a, [100, 90, 99, 99]), EQUAL, benchmark="A").full
        self.assertEqual(flat.portfolio_volatility, 0)
        self.assertIsNone(flat.diversification_ratio)
        self.assertIsNone(flat.variance_shares)

    def test_nonzero_constant_return_and_no_observed_stress(self):
        data = self.panel([100, 110, 121, "133.1"], [100, 99, 98, 101])
        report = analyze_diversification(data, EQUAL, benchmark="A")
        self.assertEqual(report.ordinary, report.full)
        self.assertEqual(report.stress, RiskSample(0))
        self.assertEqual(report.rolling, ())
        self.assertEqual(report.full.correlation, ((None, None), (None, 1.0)))
        self.assertEqual(report.full.asset_volatility[0], 0)
        self.assertAlmostEqual(report.full.diversification_ratio, 1)
        self.assertNotIn(b"NaN", json_bytes(report))

    def test_prior_close_stress_including_tie_and_recovery(self):
        data = self.panel([100, 110, 99, 90, 110, 100, 130], [100, 100, 100, 120, 100, 100, 90])
        report = analyze_diversification(data, EQUAL, benchmark="A", window=3)
        self.assertEqual(report.stress_end_sessions, tuple(self.days[3:5]))
        self.assertEqual(report.stress.observations, 2)
        self.assertEqual(report.ordinary.observations, 4)
        self.assertAlmostEqual(report.stress.correlation[0][1], -1)
        self.assertEqual(len(report.rolling), 4)
        self.assertEqual(report.rolling[1].base_close, self.days[1])
        self.assertEqual(report.rolling[1].end_close, self.days[4])
        prefix = analyze_diversification(data, EQUAL, benchmark="A", window=3, last_session=self.days[4])
        self.assertEqual(prefix.rolling, report.rolling[:2])
        self.assertEqual(prefix.stress, report.stress)
        sliced = analyze_diversification(data, EQUAL, benchmark="A", window=3,
                                         first_session=self.days[1], last_session=self.days[4])
        self.assertEqual(sliced.full, report.rolling[1].risk)

    def test_single_return_and_short_stress_sample(self):
        data = self.panel([100, 90, 92], [100, 101, 105])
        report = analyze_diversification(data, EQUAL, benchmark="A")
        self.assertEqual(report.stress, RiskSample(1))
        self.assertEqual(report.ordinary, RiskSample(1))
        first = analyze_diversification(data, EQUAL, benchmark="A", last_session=self.days[1])
        self.assertEqual(first.full, RiskSample(1))

    def test_accounting_fixture_uses_adjusted_closes(self):
        report = analyze_diversification(self.fixture, {"SPY": D(".5"), "BIL": D(".5")},
                                        benchmark="SPY", window=3)
        self.assertEqual(report.rolling[0].risk.asset_volatility, (0, 0))
        self.assertEqual(report.rolling[0].risk.correlation, ((None, None), (None, None)))

    def test_ten_assets_with_an_unheld_benchmark(self):
        names = tuple("ABCDEFGHIJ")
        bars = tuple(replace(bar, symbol=name) for bar in self.templates for name in names)
        sha = digest(json_bytes(bars))
        data = ValidatedDataset(replace(self.fixture.manifest, normalized_sha256=sha, snapshot_sha256=sha), bars)
        weights = dict.fromkeys(names, D(".1"))
        weights.update(A=D(".2"), J=D(0))
        risk = analyze_diversification(data, weights, benchmark="J").full
        self.assertEqual(len(risk.correlation), 10)
        self.assertAlmostEqual(risk.correlation[0][-1], 1)
        self.assertAlmostEqual(risk.diversification_ratio, 1)
        self.assertAlmostEqual(risk.variance_shares[0], .2)
        self.assertEqual(risk.variance_shares[-1], 0)

    def test_nearly_constant_returns_keep_variation_in_each_window(self):
        # The last two returns in each series differ by 1e-18. Both used to convert to 0.1.
        levels = [2, 1, "1.1", "1.2100000000000000011"]
        data = self.panel(levels, levels)
        report = analyze_diversification(data, EQUAL, benchmark="A", window=2)
        last = report.rolling[-1].risk
        self.assertAlmostEqual(last.portfolio_volatility, 1e-18 / sqrt(2), delta=1e-32)
        self.assertAlmostEqual(last.correlation[0][1], 1)
        self.assertAlmostEqual(last.diversification_ratio, 1)
        self.assertEqual(last, analyze_diversification(
            data, EQUAL, benchmark="A", first_session=self.days[1]).full)

    def test_extreme_returns_fail_closed(self):
        for value in ("1e200", "1e400"):
            with self.assertRaisesRegex(ValueError, "numeric range"):
                analyze_diversification(self.panel([1, value, 1], [1, 1, 1]), EQUAL, benchmark="A")

    def test_invalid_inputs_and_untrusted_panels(self):
        data = self.panel([100, 101, 102], [100, 98, 105])
        for kwargs in ({"benchmark": "other"}, {"window": True}, {"window": 1}, {"window": 2.5},
                       {"stress_drawdown": 0.1}, {"stress_drawdown": D("NaN")}, {"stress_drawdown": D(1)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                analyze_diversification(data, EQUAL, **({"benchmark": "A"} | kwargs))
        for weights in ({"A": D(1)}, {"A": D(".5"), "B": D(".25")}):
            with self.assertRaises(ValueError):
                analyze_diversification(data, weights, benchmark="A")
        missing = data.bars[:2] + data.bars[3:]
        for invalid in (
            replace(data, manifest=replace(data.manifest, data_kind=DataKind.MARKET)),
            replace(data, bars=missing, manifest=replace(data.manifest, normalized_sha256=digest(json_bytes(missing)))),
            replace(data, bars=data.bars[:-1]),
        ):
            with self.assertRaises(ValueError):
                analyze_diversification(invalid, EQUAL, benchmark="A")
