from unittest import TestCase
from statistics import NormalDist

import numpy as np

from quantlab.studio_statistics import paired


class StatisticsTests(TestCase):
    def test_holm_keeps_failures_ties_and_zero_variance(self):
        from quantlab.studio_statistics import family
        rows=[dict(index=i,total=5,state="COMPLETE",path_id="same",
                   statistics=dict(planned=5,raw_p=p)) for i,p in enumerate([.02,.01,None,.02,None])]
        rows[-1]["state"]="FAILED"
        result=family(rows)
        self.assertEqual([x["adjusted"] for x in result],[.08,.05,None,.08,None])
        self.assertEqual(result[3]["first"],1)
        with self.assertRaises(ValueError):
            family(rows[:-1])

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
        se = np.sqrt(centered@weights@centered)
        self.assertAlmostEqual(report["raw_p"],2*NormalDist().cdf(-abs(excess.sum())/se))
        self.assertAlmostEqual(report["low"],excess.sum()-spread)
        self.assertAlmostEqual(report["high"],excess.sum()+spread)
        self.assertLess(paired(data,1)["high"],report["high"])

    def test_constant_spread_has_no_significance_test(self):
        cases = dict(strategy=dict(wealth=[10000*1.001**i for i in range(1,101)]),
                     monthly=dict(wealth=[10000]*100))
        self.assertIsNone(paired(cases,1)["raw_p"])

    def test_exact_control_and_missing_day(self):
        wealth = ["10001"]*51
        pair = dict(strategy=dict(wealth=wealth),monthly=dict(wealth=wealth.copy()))
        self.assertEqual(paired(pair,5)["high"],0)
        self.assertTrue(paired(pair,5)["matches_reset"])
        wealth.pop()
        with self.assertRaises(ValueError):
            paired(pair,5)
