"""Integration checks for composable archive execution and receipt compatibility."""
from unittest import TestCase

import numpy as np

from quantlab import archive_engine, rotation_dates


class BuilderTests(TestCase):
    def setUp(self):
        self.old = dict(start_year=2025,end_year=2025,ranking="momentum",
                        lookback=252,frequency="monthly",fee_bp=5,top_n=2,min_dollar_volume=0)
        self.spec = dict(self.old,sma=0,positive=False,max_volatility=0,max_drawdown=0,
                         allocation="equal",cap_pct=100,cash_pct=0,delay=1,benchmark="")
        self.days = rotation_dates.sessions(self.spec)
        self.entry = self.days.index(rotation_dates.entry(self.spec))
        self.names = ["AAA","BBB","CCC"]
        self.returns = np.random.default_rng(83).normal(0,.012,(len(self.days)-1,3))

    def execute(self,**changes):
        return archive_engine.run(self.days,self.names,self.returns,dict(self.spec,**changes))

    def test_default_matches_original(self):
        old = archive_engine.run(self.days,self.names,self.returns,self.old)
        current = self.execute()
        self.assertNotIn("rebalances",old)
        for label in old["accounts"]:
            np.testing.assert_allclose(old["wealth"][label],current["wealth"][label],rtol=1e-12)
        self.assertEqual(current["fills"],12)
        self.assertEqual(current["detail_stride"],1)
        for row in current["rebalances"]:
            self.assertAlmostEqual(sum(p["risk"] for p in row["positions"]),1)
            self.assertAlmostEqual(sum(p["weight"] for p in row["positions"]),1)
            self.assertAlmostEqual(sum(abs(p["trade"]) for p in row["positions"])*.0005,row["fee"])

    def test_delay_freezes_ranking_and_preserves_pre_fill_cash(self):
        self.returns[:] = 0
        self.returns[self.entry-2,1]=.01
        self.returns[self.entry-1:self.entry+2,0]=1
        self.returns[self.entry+2,1]=.25
        result=self.execute(delay=3,top_n=1,fee_bp=0)
        self.assertEqual(result["wealth"]["strategy"][:4],[10000,10000,10000,12500])
        first=result["rebalances"][0]
        self.assertEqual(first["decision"],self.days[self.entry-1])
        self.assertEqual(first["fill"],self.days[self.entry+2])
        self.assertEqual(first["positions"][0]["symbol"],"BBB")

    def test_partial_investment_fees_and_empty_selection(self):
        self.returns[:] = 0
        self.returns[self.entry-2,0]=.05
        self.returns[self.entry,0]=.1
        result=self.execute(positive=True,cap_pct=25,cash_pct=10,fee_bp=100)
        row=result["rebalances"][0]
        self.assertAlmostEqual(row["cash"],.75)
        self.assertAlmostEqual(row["fee"],10000*.0025/1.0025)
        self.assertAlmostEqual(result["wealth"]["strategy"][1],10000*1.025/1.0025)
        self.returns[:]=-.001
        result=self.execute(positive=True)
        self.assertEqual(result["accounts"]["strategy"]["cost"],0)
        self.assertEqual(set(result["wealth"]["strategy"]),{10000})
        self.assertLess(result["accounts"]["reset"]["ending_wealth"],10000)

    def test_filter_counts_and_reserve(self):
        self.returns[:]=0.
        self.returns[self.entry-2]=[.03,-.04,.01]
        volumes=np.full_like(self.returns,500.)
        volumes[:self.entry-1,2]=1.
        for cash in (0,100):
            spec=dict(self.spec,min_dollar_volume=10,positive=True,sma=200,cash_pct=cash)
            result=archive_engine.run(self.days,self.names,self.returns,spec,dollar_volume=volumes)
            first=result["rebalances"][0]
            self.assertEqual(first["counts"],dict(liquid=2,passing=1,selected=1,invested=int(cash==0)))
            self.assertAlmostEqual(first["cash"],cash/100)
            self.assertEqual(result["rebalances"][1]["counts"]["liquid"],3)

    def test_invalid_plan(self):
        for invalid in (dict(delay=True),dict(delay=0),dict(delay=6),dict(benchmark="SPY"),
                        dict(benchmark=42),dict(cap_pct=0),dict(positive=1),dict(extra=1)):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                self.execute(**invalid)
        with self.assertRaises(ValueError):
            archive_engine.validate_settings(dict(self.old,sma=50),3)
