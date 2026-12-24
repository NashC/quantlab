from unittest import TestCase

from quantlab import etf_forward_grid as grid


class ForwardTests(TestCase):
    def test_selection_uses_only_previous_two_years(self):
        calls = []
        def run(start,end,width,schedule):
            calls.append((start,end))
            wealth = (width if end[:4]=="2023" else -width)+10000
            return dict(strategy=dict(ending_wealth=wealth),reset=dict(ending_wealth=10000))
        folds = grid.evaluate(grid.etf_walk._calendar(2022,2025),run)["folds"]
        self.assertEqual([f["winner"]["lookback"] for f in folds],[252,63])
        self.assertEqual(folds[0]["winner"]["frequency"],"monthly")
        self.assertEqual(folds[0]["strategy"]["ending_wealth"],9748)
        self.assertEqual(len(calls),14)
        for i,f in enumerate(folds):
            self.assertLess(f["train_end"],f["test_start"])
            self.assertEqual(calls[i*7:i*7+6],[(f["train_start"],f["train_end"])]*6)
            self.assertEqual(calls[i*7+6],(f["test_start"],f["test_end"]))

    def test_missing_session_and_partial_years_fail(self):
        days = grid.etf_walk._calendar(2023,2025)
        for dates in (days[1:],days[:-1],days[:10]+days[11:]):
            with self.assertRaises(ValueError):
                grid.evaluate(dates,None)

    def test_independent_fee_ledger_and_caps(self):
        import numpy as np
        from quantlab import rotation_dates
        from pathlib import Path
        import runpy
        ledger = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "verify_etf_trials.py"))["ledger"]
        spec = dict(start_year=2017,end_year=2020,ranking="momentum",allocation="equal",
                    top_n=3,lookback=252,frequency="monthly",delay=1,fee_bp=5,benchmark="",
                    min_dollar_volume=0,cash_pct=10,cap_pct=100,positive=False,max_volatility=0,
                    max_drawdown=0,sma=0)
        days = rotation_dates.sessions(spec)
        names = ["AAA","BBB","CCC"]
        packet = dict(days=days,instruments=[dict(code=s,asset_class="Equity" if i<2 else "Bond",
                     name="2x" if i==2 else s) for i,s in enumerate(names)])
        values = np.random.default_rng(325).normal(.0002,.01,(len(days)-1,3))
        plan = dict(start=rotation_dates.entry(spec),end=days[-1],symbols=names,settings=spec,
                    builder=dict(entry="none",period=50,exit_drawdown=0,volatility_target=0,
                                 limits=dict(asset_cap=40,flagged_cap=10,correlation=0)))
        folds = grid.analyze(plan,packet,values,None,None)["folds"]
        self.assertEqual(len(folds),2)
        def check(start,end,frequency):
            lo,hi = days.index(start),days.index(end)
            orders = {i:{0:.2,1:.2,2:.1} for i in range(lo,hi+1)
                      if days[i][:7]!=days[i-1][:7] and
                      (frequency=="monthly" or int(days[i][5:7])%3==1)}
            path,fee = ledger(values[:hi],lo,orders)
            return path[-1],fee
        for fold in folds:
            for t in fold["candidates"]:
                wealth,_ = check(fold["train_start"],fold["train_end"],t["frequency"])
                self.assertAlmostEqual(wealth,t["wealth"])
            wealth,fee = check(fold["test_start"],fold["test_end"],fold["winner"]["frequency"])
            self.assertAlmostEqual(wealth,fold["strategy"]["ending_wealth"])
            self.assertAlmostEqual(fee,fold["strategy"]["cost"])
