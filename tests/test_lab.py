"""Exercise the standalone lab and independently reproduce its embedded numbers."""

import json
import os
import subprocess
import sys
import unittest
from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from quantlab.dashboard.builder import synthetic_dataset
from quantlab.risk_simulation import _fit_normal


class ResearchLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as tmp:
            page = Path(tmp) / "lab.html"
            archive = Path(tmp) / "never-open"
            subprocess.run([sys.executable, "-B", "-m", "quantlab", "dashboard", "--lab", "--out", str(page)],
                           env=dict(os.environ, QL_HOME=str(archive)), check=True, capture_output=True)
            cls.html = page.read_text()
            cls.archive_created = archive.exists()
            cls.mode = page.stat().st_mode & 0o777
        cls.data = json.loads(cls.html.split('id="lab-data">')[1].split("</script>")[0])
        cls.prices = synthetic_dataset()

    def test_standalone_synthetic_export(self):
        self.assertFalse(self.archive_created)
        self.assertEqual(self.mode, 0o600)
        self.assertIn("default-src 'none'", self.html)
        self.assertNotIn("/*DATA*/", self.html)
        self.assertTrue(self.data["macro"]["synthetic"])
        self.assertTrue(self.data["demo"]["synthetic"])
        self.assertFalse(self.data["demo"]["research_authorized"])
        for option in ["--registry", "--portfolio", "--run=anything", "--pages=anything"]:
            result = subprocess.run([sys.executable, "-B", "-m", "quantlab", "dashboard", "--lab", option],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("registry" if option.startswith("--pages") else "not allowed", result.stderr)

    def test_grid_to_scenario_identity_and_recovery_accounting(self):
        risk = self.data["risk"]
        seen = {}
        for key, methods in self.data["allocation"]["cases"].items():
            for method, fit in methods.items():
                index = risk["links"][key][method]
                scenario = risk["results"][index]
                weights = tuple(sorted((s, Decimal(w)) for s, w in fit["weights"].items()))
                self.assertEqual(weights, tuple(sorted((s, Decimal(w)) for s, w in scenario["weights"].items())))
                self.assertEqual(seen.setdefault(weights, index), index)
        self.assertEqual(set(seen.values()), set(range(len(risk["results"]))))
        for scenario in risk["results"]:
            self.assertEqual(scenario["snapshot_sha256"], self.prices.manifest.snapshot_sha256)
            self.assertEqual(scenario["data_kind"], "synthetic")
            self.assertLess(scenario["last_session"], self.data["demo"]["entry"])
            self.assertEqual(set(scenario["models"]), {"circular_block", "gaussian_log"})
            for row in scenario["models"].values():
                worst = row["worst_episode"]
                total = worst["no_drawdown_paths"] + worst["recovered_paths"] + worst["censored_paths"]
                self.assertEqual(total, 1000)
                self.assertLessEqual(worst["censored_paths"], row["underwater_at_horizon"]["paths"])

    def panel(self, year_start, year_end):
        symbols = ("BIL", "IEF", "SPY")
        return np.column_stack([[float(b.adjusted_close) for b in self.prices.bars
                                 if b.symbol == s and year_start <= b.session.year <= year_end]
                                for s in symbols])

    def test_reconstruct_all_circular_paths_by_multiplying_price_ratios(self):
        # Independent of production's batched log sums and path measurement code.
        prices = self.panel(2022, 2023)
        gross = prices[1:] / prices[:-1]
        rng = np.random.default_rng(np.random.SeedSequence(52).spawn(1)[0])
        starts = rng.integers(500, size=(1000, 12))
        rows = np.concatenate([(starts[:, [i]] + np.arange(21)) % 500 for i in range(12)], axis=1)
        factors = gross[rows[:, :251]].cumprod(axis=1)
        self.check_paths(factors, "circular_block")

    def test_reconstruct_gaussian_paths_and_check_calibration(self):
        # Keep the platform's SVD orientation, but verify the moments and
        # independently compound the whole Gaussian stream without batching.
        columns = [[bar.adjusted_close for bar in self.prices.bars
                    if bar.symbol == symbol and bar.session.year < 2024] for symbol in ("BIL", "IEF", "SPY")]
        with localcontext(prec=50):
            logs = np.log(np.array([[float(b / a) for a, b in zip(col, col[1:])] for col in columns]).T.copy())
        mean, factor = _fit_normal(logs)
        np.testing.assert_allclose(factor.T @ factor, np.cov(logs.T), rtol=1e-10)
        np.testing.assert_allclose(mean, logs.mean(axis=0), atol=1e-16, rtol=0)
        rng = np.random.default_rng(np.random.SeedSequence(52).spawn(2)[1])
        draws = logs.mean(axis=0) + rng.normal(size=(1000, 251, 3)) @ factor
        self.check_paths(np.cumprod(np.exp(draws), axis=1), "gaussian_log")

    def check_paths(self, factors, model_name):
        benchmark = factors.mean(axis=2)
        high = np.maximum(1, np.maximum.accumulate(benchmark, axis=1))
        benchmark_loss = (1 - benchmark / high).max(axis=1)
        for scenario in self.data["risk"]["results"]:
            model = scenario["models"][model_name]
            wealth = factors @ [float(scenario["weights"][s]) for s in ("BIL", "IEF", "SPY")]
            peak = np.maximum(1, np.maximum.accumulate(wealth, axis=1))
            depth = ((peak - wealth) / peak).max(axis=1)
            gain = wealth[:, -1] - benchmark[:, -1]
            relief = benchmark_loss - depth
            paired = model["vs_first"]
            bins = [-np.inf, -1e-12, 1e-12, np.inf]
            expected = np.histogram2d(gain, relief, bins=bins)[0][::-1, ::-1]
            np.testing.assert_array_equal(paired["counts"], expected)
            self.assertEqual(model["terminal_loss_frequency"], (wealth[:, -1] < 1).mean())
            self.assertEqual(model["underwater_at_horizon"]["paths"], (wealth[:, -1] < peak[:, -1]).sum())
            for level in (1, 2, 5, 10, 20, 30, 50):
                self.assertEqual(model["drawdown_at_least"][f"{level}%"], (depth >= level / 100).mean())
            for summary, values in [(model["terminal_wealth_multiple"], wealth[:, -1]),
                                    (model["maximum_drawdown"], depth),
                                    (paired["return_gap"], gain), (paired["drawdown_relief"], relief)]:
                ordered = sorted(values)
                for label, index in [("p05", 49), ("p50", 499), ("p95", 949)]:
                    self.assertAlmostEqual(summary[label], ordered[index], places=12)

    def test_paired_intervals_by_direct_resampling_without_prefix_sums(self):
        demo = self.data["demo"]
        prices = self.panel(2024, 2024)
        growth = prices / prices[0]

        def returns(name):
            weights = demo["scenarios"][name]["weights"]
            series = growth @ [float(weights[s]) for s in ("BIL", "IEF", "SPY")]
            return np.diff(series) / series[:-1]

        panel = np.column_stack([returns(k) - returns("equal_weight") for k in ("0", "0.5", "1")])
        mean = panel.mean(axis=0)
        rng = np.random.default_rng(54)
        blocks = rng.integers(251, size=(4999, 12))
        dates = (np.repeat(blocks, 21, axis=1) + np.tile(np.arange(21), 12)) % 251
        errors = panel[dates[:, :251]].mean(axis=1) - mean
        radius = sorted(abs(errors).max(axis=1))[4749]
        for i, row in enumerate(demo["inference"]["trials"]):
            self.assertAlmostEqual(row["mean_daily_excess"], mean[i], places=14)
            low, high = np.percentile(errors[:, i], [2.5, 97.5])
            np.testing.assert_allclose(row["basic_ci"], mean[i] - np.array([high, low]), atol=1e-14, rtol=0)
            np.testing.assert_allclose(row["simultaneous_ci"], mean[i] + np.array([-radius, radius]),
                                       atol=1e-14, rtol=0)
            self.assertEqual(row["p_one_sided"], (1 + sum(errors[:, i] >= mean[i])) / 5000)
