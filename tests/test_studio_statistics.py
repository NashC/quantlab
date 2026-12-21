from unittest import TestCase
from statistics import NormalDist

import numpy as np

from quantlab.studio_statistics import paired


class StatisticsTests(TestCase):
    def test_against_direct_bartlett_matrix(self):
        rng = np.random.default_rng(20)
        sample = rng.standard_normal((2,252))*.01
        data = {k:dict(wealth=list(10000*(1+x).cumprod()))
                for k,x in zip(("strategy","monthly"),sample)}
        report = paired(data,144)
        excess = sample[0]-sample[1]
        centered = excess-excess.mean()
        times = np.arange(len(centered))
        weights = np.maximum(1-np.abs(times[:,None]-times)/22,0)
        spread = np.sqrt(centered@weights@centered)*NormalDist().inv_cdf(1-.025/144)
        self.assertAlmostEqual(report["low"],excess.sum()-spread)
        self.assertAlmostEqual(report["high"],excess.sum()+spread)
        self.assertLess(paired(data,1)["high"],report["high"])

    def test_exact_control_and_missing_day(self):
        wealth = ["10001"]*51
        pair = dict(strategy=dict(wealth=wealth),monthly=dict(wealth=wealth.copy()))
        self.assertEqual(paired(pair,5)["high"],0)
        self.assertTrue(paired(pair,5)["matches_reset"])
        wealth.pop()
        with self.assertRaises(ValueError):
            paired(pair,5)
