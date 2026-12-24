from copy import deepcopy
from unittest import TestCase

import numpy as np

from quantlab import etf_combinations, rotation_dates


class CombinationTests(TestCase):
    def setUp(self):
        self.spec = dict(start_year=2020,end_year=2020,ranking="momentum",allocation="equal",
                         top_n=1,lookback=63,frequency="monthly",delay=2,fee_bp=5,benchmark="SPY",
                         min_dollar_volume=0,cash_pct=0,cap_pct=100,positive=False,max_volatility=0,
                         max_drawdown=0,sma=0)
        self.days = rotation_dates.sessions(self.spec)
        self.start = rotation_dates.entry(self.spec)
        self.i = self.days.index(self.start)
        self.plan = dict(start=self.start,end=self.days[self.i+3],settings=self.spec,
                         symbols=["SPY","TLT"])
        self.values = np.zeros((len(self.days)-1,2))
        self.values[self.i,0] = .5
        self.values[self.i+1,0] = .1

    def rows(self):
        benchmark = self.values[:,0] if self.spec["benchmark"] else None
        return etf_combinations.analyze(self.plan,dict(days=self.days),self.values,None,benchmark)["rows"]

    def test_passive_cost_delay_and_visible_flat_volatility_errors(self):
        rows = self.rows()
        self.assertEqual(len(rows),10)
        self.assertIn("error",rows[1])
        self.assertAlmostEqual(rows[-1]["ending_wealth"],10600/1.0005)
        self.assertAlmostEqual(rows[-2]["ending_wealth"],11000/1.0005)
        self.assertAlmostEqual(rows[-3]["ending_wealth"],10500/1.0005)
        self.assertAlmostEqual(rows[-1]["cost"],5/1.0005)
        self.assertEqual(rows[-1]["start"],self.start)

    def test_same_custom_controls_and_unmodified_plan(self):
        self.values[:] = np.random.default_rng(9).normal(0,.01,self.values.shape)
        self.plan["builder"] = dict(entry="none",period=50,exit_drawdown=0,volatility_target=0)
        self.spec.update(cash_pct=100,benchmark="")
        self.plan["symbols"] = ["AAA","BBB"]
        before = deepcopy(self.plan)
        rows = self.rows()
        self.assertEqual(len(rows),8)
        self.assertEqual(len({r["model"] for r in rows}),8)
        for r in rows[:6]:
            self.assertEqual(r["ending_wealth"],10000.)
            self.assertEqual(r["cost"],0.)
        self.assertGreater(rows[-1]["cost"],0)
        self.assertEqual(self.plan,before)

    def test_reject_unranked_mixed_or_late(self):
        for change in (dict(end="2021-01-04"),dict(portfolio={}),dict(settings=dict(self.spec,top_n=0))):
            with self.assertRaises(ValueError):
                etf_combinations.analyze(dict(self.plan,**change),dict(days=self.days),self.values,None,None)

    def test_independent_rank_sizing_and_fee_ledger(self):
        from math import prod
        from statistics import stdev, mean
        from pathlib import Path
        import runpy
        ledger = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts"/"verify_etf_trials.py"))["ledger"]
        self.spec.update(top_n=2,delay=1)
        self.plan.update(symbols=["SPY","TLT","XXX","YYY"],end=self.days[-1])
        self.values=np.random.default_rng(180).normal(.001,.012,(len(self.days)-1,4))
        rows=self.rows()
        for index,row in enumerate(rows[:6]):
            orders={}
            for i in range(self.i,len(self.days)):
                if self.days[i][:7]==self.days[i-1][:7]:
                    continue
                history=self.values[i-64:i-1].T.tolist()
                vols=[stdev(col) for col in history]
                scores=[[prod(1+x for x in col) for col in history],
                        [-v for v in vols],[mean(col)/v for col,v in zip(history,vols)]][index//2]
                top=sorted(range(4),key=lambda j:-scores[j])[:2]
                w=[1/vols[j] if index%2 else 1 for j in top]
                orders[i]={j:x/sum(w) for j,x in zip(top,w)}
            path,fees=ledger(self.values,self.i,orders)
            self.assertAlmostEqual(row["ending_wealth"],path[-1])
            self.assertAlmostEqual(row["cost"],fees)
            self.assertAlmostEqual(row["vs_reset"],path[-1]-rows[6]["ending_wealth"])

    def test_candidates_have_exact_paths_without_return_columns(self):
        self.values = np.random.default_rng(52).normal(0,.01,self.values.shape)
        result=etf_combinations.analyze(self.plan,dict(days=self.days),self.values,None,
                                        self.values[:,0],include_paths=True)
        candidates = [r for r in result["rows"] if "funding" in r]
        self.assertEqual(len(candidates),7)
        for r in candidates:
            f = r["funding"]
            self.assertEqual(f["strategy"][-1],r["ending_wealth"])
            self.assertEqual(f["charges"],r["cost"])
            self.assertEqual(f["entry"],1)
            self.assertNotIn("columns",f)
