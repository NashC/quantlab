from unittest import TestCase
import json

import numpy as np

from quantlab import rotation_dates, studio_frontier as frontier


class FrontierTests(TestCase):
    def setUp(self):
        self.spec = dict(schema=1, symbols=["AAA", "BBB"], equities=["AAA"], equity_cap_pct=100,
                         top_n=1, frequency="quarterly", lookback=63, fee_bp=5)
        self.days = rotation_dates.sessions(self.spec)
        self.index = self.days.index(rotation_dates.entry(self.spec))
        self.panel = {}
        for i, name in enumerate(["AAA", "BBB", "BIL"]):
            changes = np.array([.001, .0003, .0001])[i] + (.01/(i+1))*np.sin(
                np.arange(63)*(i+1)*2*np.pi/63)
            levels = np.r_[np.ones(self.index-63), np.cumprod(1+changes), 1e9]
            self.panel[name] = [dict(date=d, total_index=str(float(v))) for d,v in zip(self.days, levels)]

    def analyze(self, **options):
        return frontier.analyze(self.panel, dict(self.spec, **options), self.index)

    def test_closed_form_and_lag(self):
        report = self.analyze()
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["through"], self.days[self.index-1])
        self.assertEqual(len(report["points"]), 11)
        # Orthogonal sine waves give independent sample variances in ratio 4 to 1.
        for point,w in zip(report["points"], np.linspace(.2, 1, 11), strict=True):
            self.assertAlmostEqual(point["weights"]["AAA"], w)
            self.assertAlmostEqual(point["expected_return"], 252*(.001*w+.0003*(1-w)))
            self.assertAlmostEqual(point["volatility"]**2,
                                   252*63/124*(.01**2*w*w+.005**2*(1-w)**2))
        self.panel["AAA"][self.index].clear()
        self.assertEqual(self.analyze(top_n=2), report)

    def test_cap_and_fixed_reserve(self):
        binding = self.analyze(equity_cap_pct=10)["points"]
        self.assertEqual(len(binding), 1)
        self.assertAlmostEqual(binding[0]["weights"]["AAA"], .1)
        self.assertEqual(binding[0]["weights"]["BIL"], 0)
        for cap in (0, 70):
            for p in self.analyze(equities=["AAA","BBB"], equity_cap_pct=cap)["points"]:
                self.assertAlmostEqual(p["weights"]["BIL"], 1-cap/100)

    def test_random_feasible_directions(self):
        # Independent first-order check against random portfolios on the same return plane.
        rng = np.random.default_rng(73)
        for count in (3, 6, 11):
            raw = rng.normal(size=(count, count))
            cov = raw @ raw.T + np.eye(count)*.05
            mu = rng.normal(size=count)
            equity = np.arange(count) < 2
            vertices = frontier._vertices(equity, .4)
            bets = rng.dirichlet(np.ones(count), 8000)
            bets = bets[bets[:, equity].sum(axis=1) <= .4]
            w = frontier._minimum(vertices, cov)
            self.assertGreaterEqual(np.min((bets-w) @ cov @ w), -1e-9)
            target = np.median(bets @ mu)
            lo, hi = bets[bets @ mu < target], bets[bets @ mu > target]
            t = ((target-lo @ mu)/((hi-lo) @ mu))[:,None]
            check = lo + t*(hi-lo)
            w = frontier._minimum(frontier._section(vertices, mu, target), cov)
            self.assertAlmostEqual(w @ mu, target)
            self.assertGreaterEqual(np.min((check-w) @ cov @ w), -1e-9)

    def test_excluded_flat_asset_does_not_block_feasible_weights(self):
        for row in self.panel["AAA"]:
            row["total_index"] = "1"
        point = self.analyze(equity_cap_pct=0)["points"][0]
        self.assertEqual(point["weights"]["BBB"],1)

    def test_invalid_data(self):
        with self.assertRaises(ValueError):
            frontier.analyze(self.panel, self.spec, self.index+1)
        for row in self.panel["AAA"]:
            row["total_index"] = "1"
        with self.assertRaisesRegex(ValueError, "Unstable"):
            self.analyze()
        self.panel["AAA"][self.index-1]["date"] = "missing"
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.analyze()
