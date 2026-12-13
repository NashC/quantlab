"""Independent analytic, cutoff and accounting checks for P5.1."""

import unittest
from dataclasses import replace
from decimal import Decimal as D
from math import sqrt
from pathlib import Path

from quantlab.allocation import construct_allocations
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.fixture import load_fixture
from quantlab.portfolio import ordered_weights, simulate_portfolio

RETURNS = {
    "A": (10, -10, 10, -10),
    "B": (20, 20, -20, -20),
    "C": (40, -40, -40, 40),
}


class AllocationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = (Path(__file__).parent / "fixtures").glob("accounting-*")
        cls.data, *_ = load_fixture({p.name: p.read_bytes() for p in files})
        cls.rows = [bar for bar in cls.data.bars if bar.symbol == "SPY"]
        cls.start, cls.end = cls.rows[0].session, cls.rows[4].session

    def panel(self, returns=RETURNS, after=1):
        bars = []
        for s, changes in returns.items():
            price = D(100)
            for bar, change in zip(self.rows, (0, *changes, 0, after, 0), strict=True):
                price *= 1 + D(change) / 100
                bars.append(replace(bar, symbol=s, adjusted_close=price))
        sha = digest(json_bytes(bars))
        manifest = replace(self.data.manifest, normalized_sha256=sha, snapshot_sha256=sha)
        return ValidatedDataset(manifest, tuple(bars))

    def fit(self, dataset=None, names=("C", "A", "B"), **kwargs):
        return construct_allocations(dataset or self.panel(), names, first_session=self.start,
                                     last_session=self.end, **kwargs)

    def check_weights(self, allocation, expected):
        ordered_weights(allocation.weights)
        for s, weight in expected.items():
            self.assertAlmostEqual(float(allocation.weights[s]), weight, places=9)
        self.assertAlmostEqual(sum(allocation.variance_shares.values()), 1)

    def test_orthogonal_returns_inverse_variance_and_inverse_volatility(self):
        report = self.fit()
        self.assertEqual(report.observations, 4)
        self.assertEqual(report.symbols, ("A", "B", "C"))
        self.assertEqual(report.data_kind, DataKind.SYNTHETIC)
        self.check_weights(report.equal_weight, dict.fromkeys("ABC", 1 / 3))
        self.check_weights(report.minimum_variance, dict(A=16 / 21, B=4 / 21, C=1 / 21))
        self.check_weights(report.risk_parity, dict(A=4 / 7, B=2 / 7, C=1 / 7))
        self.assertAlmostEqual(report.minimum_variance.daily_volatility, sqrt(.04 / 3 * 16 / 21))
        self.assertLess(report.risk_parity.max_share_deviation, 1e-9)
        self.assertLess(report.minimum_variance.optimality_gap, 1e-9)
        self.assertEqual(json_bytes(report), json_bytes(self.fit(names=("A", "B", "C"))))

    def test_correlated_case_and_covariance_shrinkage(self):
        # B = A/2 + independent noise at twice A's volatility.
        data = self.panel(dict(RETURNS, B=(25, 15, -15, -25)))
        fit = self.fit(data, ("B", "A"), shrinkage=D(0))
        self.check_weights(fit.minimum_variance, dict(A=3.75 / 4.25, B=.5 / 4.25))
        self.check_weights(fit.risk_parity, dict(A=sqrt(4.25) / (1 + sqrt(4.25))))
        diagonal = self.fit(data, ("A", "B"), shrinkage=D(1))
        self.assertEqual(diagonal.covariance[0][1], 0)
        self.check_weights(diagonal.minimum_variance, dict(A=4.25 / 5.25))

    def test_shrinkage_does_not_replace_unshrunk_risk(self):
        doubled = self.panel(dict(RETURNS, B=RETURNS["A"]))
        hedge = self.panel(dict(RETURNS, B=tuple(-v for v in RETURNS["A"])))
        for panel, sigma in [(doubled, sqrt(.04 / 3)), (hedge, 0)]:
            fit = self.fit(panel, ("A", "B"), shrinkage=D(1))
            self.assertAlmostEqual(fit.fitted_condition_number, 1)
            for mandate in (fit.equal_weight, fit.minimum_variance, fit.risk_parity):
                self.assertAlmostEqual(mandate.daily_volatility, sqrt(.02 / 3))
                self.assertAlmostEqual(mandate.sample_daily_volatility, sigma)
                if sigma == 0:
                    self.assertIsNone(mandate.sample_variance_shares)
                else:
                    self.assertAlmostEqual(mandate.sample_variance_shares["A"], .5)
                self.assertAlmostEqual(mandate.effective_holdings, 2)
                self.assertEqual(mandate.at_floor, ())
                self.assertEqual(mandate.at_cap, ())

    def test_binding_constraints_and_parity_diagnostic(self):
        fit = self.fit(bounds={"A": (D(0), D(".4")), "C": (D(".18"), D(".7"))})
        self.check_weights(fit.minimum_variance, dict(A=.4, B=.42, C=.18))
        self.assertEqual(fit.risk_parity.weights["A"], D(".4"))
        self.assertEqual(fit.minimum_variance.at_cap, ("A",))
        self.assertEqual(fit.minimum_variance.at_floor, ("C",))
        self.assertGreater(fit.risk_parity.max_share_deviation, .1)
        self.assertLess(fit.risk_parity.optimality_gap, 1e-8)
        # Independently check the parity ratio on a feasible triangular grid.
        def ratio(a, b, c):
            return sqrt(a*a + 4*b*b + 16*c*c) / (a*b*c)**(1/3)
        fitted = ratio(*map(float, fit.risk_parity.weights.values()))
        for i in range(1, 41):
            for j in range(18, min(71, 100 - i)):
                self.assertLessEqual(fitted, ratio(i, 100 - i - j, j) + 1e-12)

    def test_fully_pinned_mix_and_projected_control(self):
        for bounds in ({"A": (D(".6"), D(".6"))},
                       {s: (D(0), D(w)) for s, w in zip("ABC", (".6", ".2", ".2"), strict=True)}):
            report = self.fit(bounds=bounds)
            self.check_weights(report.equal_weight, dict(A=.6, B=.2, C=.2))
        self.assertEqual(report.minimum_variance.weights, report.risk_parity.weights)

    def test_fit_precedes_simulation_and_ignores_later_prices(self):
        panel = self.panel()
        fit = self.fit(panel)
        changed = self.fit(self.panel(after=-80))
        self.assertNotEqual(fit.snapshot_sha256, changed.snapshot_sha256)
        self.assertEqual(fit.minimum_variance, changed.minimum_variance)
        self.assertEqual(fit.risk_parity, changed.risk_parity)
        for allocation in (fit.risk_parity, fit.minimum_variance, fit.equal_weight):
            result = simulate_portfolio(panel, allocation.weights, first_session=self.rows[5].session,
                                        fee_basis_points_per_leg=D(0))
            self.assertGreater(result.ledger[0].session, fit.last_session)
            self.assertEqual(result.ending_wealth_usd, 10100)

    def test_reject_infeasible_bounds_bad_precision_and_wrong_symbols(self):
        for bounds in ({"D": (D(0), D(1))}, {"A": (D(0), D(0))}, {"A": (0, .4)},
                       {"A": (D(1), D(1))}, {"A": (D(".50000000001"), D(1))},
                       {"A": (D(1), D(".5"))}, {"A": (D("NaN"), D(".5"))},
                       dict.fromkeys("ABC", (D(0), D(".3")))):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                self.fit(bounds=bounds)
        for invalid in ("ABC", ("A", "A"), ("A",), ("A", "Z")):
            with self.assertRaises(ValueError):
                self.fit(names=invalid)
        for shrink in (1, D(-1), D("Infinity")):
            with self.assertRaises(ValueError):
                self.fit(shrinkage=shrink)

    def test_reject_short_unverified_constant_or_singular_panels(self):
        panel = self.panel()
        with self.assertRaises(ValueError):
            self.fit(replace(panel, manifest=replace(panel.manifest, data_kind=DataKind.MARKET)))
        with self.assertRaises(ValueError):
            self.fit(replace(panel, bars=panel.bars[1:]))
        with self.assertRaises(ValueError):
            construct_allocations(panel, ("A", "B", "C"), first_session=self.start,
                                  last_session=self.rows[3].session)
        with self.assertRaises(ValueError):
            self.fit(self.panel(dict(RETURNS, A=(0, 0, 0, 0))))
        duplicate = self.panel(dict(RETURNS, A=RETURNS["B"]))
        with self.assertRaises(ValueError):
            self.fit(duplicate, shrinkage=D(0))
        self.assertLess(self.fit(duplicate).risk_parity.max_share_deviation, 1e-9)
