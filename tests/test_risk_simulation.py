"""Independent arithmetic checks of synthetic scenario paths."""

import unittest
from dataclasses import replace
from decimal import Decimal as D, localcontext
from functools import cache
from pathlib import Path

import numpy as np

from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.fixture import load_fixture
from quantlab.portfolio import simulate_portfolio
from quantlab.risk_simulation import (
    _blocks, _fit_normal, _growth, _measure, _paired, _portfolio_wealth, _summarize, simulate_mandates, simulate_risk,
)

HALF = {"SPY": D(".5"), "BIL": D(".5")}


@cache
def _panel():
    files = Path(__file__).parent / "fixtures"
    return load_fixture({p.name: p.read_bytes() for p in files.glob("accounting-*")})[0]


def _dataset(bars):
    bars = tuple(bars)
    key = digest(json_bytes(bars))
    return ValidatedDataset(replace(_panel().manifest, snapshot_sha256=key, normalized_sha256=key), bars)


class RiskSimulationTest(unittest.TestCase):
    def test_joint_circular_blocks_and_partial_final_block(self):
        rows = np.array([[1, 11], [2, 12], [3, 13], [4, 14]])

        class Starts:
            def integers(self, high, size):
                self.shape = high, size
                return np.array([[2, 0], [3, 1]])

        rng = Starts()
        sample = _blocks(rows, rng, 2, 5, 3)
        self.assertEqual(rng.shape, (4, (2, 2)))
        np.testing.assert_array_equal(sample, rows[[[2, 3, 0, 0, 1], [3, 0, 1, 1, 2]]])

    def test_singular_normal_matches_unbiased_sample_covariance(self):
        logs = np.array([[.03, -.06, .01, 0], [.05, -.10, .01, 0], [-.02, .04, .01, 0]])
        mean, factor = _fit_normal(logs)
        np.testing.assert_allclose(mean, [.02, -.04, .01, 0])
        np.testing.assert_allclose(factor.T @ factor, np.cov(logs.T), atol=1e-17)
        np.testing.assert_array_equal(factor[:, 2:], 0)

    def test_sleeves_drift_without_rebalancing(self):
        # Input 0.5/0.5. Resetting daily would end at 2.25 instead of 2.
        draws = np.log([[[2, 1], [1, 2]]])
        np.testing.assert_allclose(_portfolio_wealth(_growth(draws), [.5, .5]), [[1, 1.5, 2]])

    def test_earliest_worst_latest_peak_conditioning_and_censoring(self):
        wealth = np.array([
            [1, 1, .5, .75, 1, .5],  # Recovered first maximum even with another open loss.
            [1, .8, .7, .6, .6, .9],  # Still below initial wealth.
            [1, 1, 1, 1, 1, 1],
            [1, 1.2, 1.2, 1.1, 1.1, .6],  # Ends at the worst drawdown.
        ])
        summary = _summarize([_measure(wealth[:2]), _measure(wealth[2:])])
        self.assertEqual(summary["terminal_loss_frequency"], .75)
        self.assertEqual(summary["drawdown_at_least"]["50%"], .5)
        self.assertEqual(summary["drawdown_at_least"]["30%"], .75)
        self.assertEqual(summary["maximum_drawdown"]["p50"], .4)
        episode = summary["worst_episode"]
        self.assertEqual(episode["recovered_paths"], 1)
        self.assertEqual(episode["censored_paths"], 2)
        self.assertEqual(episode["no_drawdown_paths"], 1)
        self.assertEqual(episode["peak_to_recovery_sessions"]["p50"], 3)
        self.assertEqual(episode["trough_to_recovery_sessions"]["p50"], 2)
        self.assertEqual(episode["censored_peak_age_sessions"], dict(p05=3, p50=3, p95=5))
        self.assertEqual(episode["censored_trough_age_sessions"], dict(p05=0, p50=0, p95=2))

    def test_longest_spell_and_open_loss_can_differ_from_deepest_episode(self):
        wealth = np.array([[1., .5, 1., 2., 1.8, 1.7, 1.9], [1., 1., 1., 1., 1., 1., 1.]])
        result = _summarize([_measure(wealth)])
        self.assertEqual(result["terminal_loss_frequency"], 0)
        self.assertEqual(result["worst_episode"]["censored_paths"], 0)
        self.assertEqual(result["longest_underwater_sessions"]["p95"], 3)
        end = result["underwater_at_horizon"]
        self.assertEqual(end["frequency"], .5)
        self.assertEqual(end["age_sessions"]["p05"], 3)
        self.assertAlmostEqual(end["drawdown"]["p95"], .05)
        flat = _summarize([_measure(wealth[1:])])
        self.assertIsNone(flat["underwater_at_horizon"]["age_sessions"])

    def test_flat_and_constant_loss_panels_match_accounting(self):
        sessions = sorted({b.session for b in _panel().bars})[:3]
        for prices, drawdown in (((100, 100, 100), 0), ((100, 90, 81), .19)):
            dataset = _dataset(replace(b, adjusted_close=D(prices[sessions.index(b.session)]))
                               for b in _panel().bars if b.session in sessions)
            expected = simulate_portfolio(dataset, HALF, starting_cash_usd=D(1), fee_basis_points_per_leg=D(0))
            result = simulate_risk(dataset, HALF, paths=8, horizon=2, block=2)
            for model in result["models"].values():
                self.assertAlmostEqual(model["terminal_wealth_multiple"]["p50"], float(expected.ending_wealth_usd))
                self.assertAlmostEqual(model["maximum_drawdown"]["p95"], drawdown)
                self.assertEqual(model["worst_episode"]["censored_paths"], 8 if drawdown else 0)
                self.assertIsNone(model["worst_episode"]["peak_to_recovery_sessions"])

    def test_seeded_replay_and_no_dependence_on_future_prices(self):
        sessions = sorted({b.session for b in _panel().bars})
        data = _dataset(replace(b, adjusted_close=D(80)) if b.session == sessions[1] else b
                        for b in _panel().bars)
        params = dict(block=2, paths=31, seed=10, horizon=9, last_session=sessions[3])
        saved = simulate_risk(data, HALF, **params)
        with localcontext(prec=5):
            again = simulate_risk(data, dict(reversed(HALF.items())), **params)
        self.assertEqual(json_bytes(saved), json_bytes(again))
        self.assertEqual(saved["calibration_intervals"], 3)
        longer = _dataset(replace(b, adjusted_close=D(999)) if b.session > sessions[3] else b for b in data.bars)
        self.assertEqual(saved["models"], simulate_risk(longer, HALF, **params)["models"])
        changed = simulate_risk(data, HALF, **(params | dict(block=1)))
        self.assertEqual(saved["models"]["gaussian_log"], changed["models"]["gaussian_log"])
        self.assertNotEqual(saved["models"]["circular_block"], changed["models"]["circular_block"])
        fresh = simulate_risk(data, HALF, **(params | dict(seed=11)))
        for model in saved["models"]:
            self.assertNotEqual(saved["models"][model], fresh["models"][model])

    def test_invalid_boundaries_and_data_rejected(self):
        data = _panel()
        for bad in (dict(seed=True), dict(seed=-1), dict(horizon=0), dict(paths=0),
                    dict(paths=100000, horizon=10000), dict(block=0), dict(block=9999)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                simulate_risk(data, HALF, **(dict(block=2) | bad))
        with self.assertRaises(ValueError):
            simulate_risk(data, {"BIL": D(".9")}, block=1)
        with self.assertRaisesRegex(ValueError, "synthetic"):
            simulate_risk(replace(data, manifest=replace(data.manifest, data_kind=DataKind.MARKET)), HALF)
        with self.assertRaises(ValueError):
            simulate_risk(_dataset(data.bars[:2] + data.bars[3:]), HALF, block=1)
        with self.assertRaises(ValueError):
            simulate_risk(replace(data, bars=data.bars[:-1]), HALF, block=1)

    def test_paired_signs_ties_and_differences_before_quantiles(self):
        base = [dict(terminal=np.array([1., 1.1, 1.2, 1.3]), loss=np.array([.3, .1, .4, .2]))]
        other = [dict(terminal=np.array([1.05, 1.1, 1., 1.4]), loss=np.array([.1, .1, .5, .3]))]
        paired = _paired(other, base)
        self.assertEqual(paired["counts"], [[1, 0, 1], [0, 1, 0], [0, 0, 1]])
        self.assertAlmostEqual(paired["return_gap"]["p50"], 0)
        self.assertAlmostEqual(paired["drawdown_relief"]["p50"], -.1)

    def test_shared_draws_preserve_each_standalone_scenario(self):
        params = dict(paths=25, horizon=9, block=2, seed=4)
        weights = [HALF, {"SPY": D(0), "BIL": D(1)}]
        reports = simulate_mandates(_panel(), weights, **params)
        for i, report in enumerate(reports):
            for model in report["models"].values():
                paired = model.pop("vs_first")
                self.assertEqual(sum(map(sum, paired["counts"])), 25)
                if not i:
                    self.assertEqual(paired["counts"][1][1], 25)
            self.assertEqual(report, simulate_risk(_panel(), weights[i], **params))
        for mandates in ([], [HALF, {"BIL": D(1)}]):
            with self.assertRaises(ValueError):
                simulate_mandates(_panel(), mandates, **params)
