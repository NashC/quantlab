from unittest import TestCase

import numpy as np

from quantlab import archive_strategy, etf_forward_grid, etf_grid_account, rotation_dates


class SwitchingTests(TestCase):
    def setUp(self):
        self.spec = dict(start_year=2017,end_year=2020,ranking="momentum",allocation="equal",
                         top_n=1,lookback=63,frequency="monthly",delay=2,fee_bp=5,benchmark="AAA",
                         min_dollar_volume=0,cash_pct=0,cap_pct=100,positive=False,max_volatility=0,
                         max_drawdown=0,sma=0)
        self.days = rotation_dates.sessions(self.spec)
        self.packet = dict(days=self.days)
        self.values = np.random.default_rng(5).normal(.001,.01,(len(self.days)-1,2))
        self.plan = dict(start=rotation_dates.entry(self.spec),end=self.days[-1],
                         symbols=["AAA","BBB"],settings=self.spec)
        self.folds = etf_forward_grid.analyze(self.plan,self.packet,self.values,None,self.values[:,0])["folds"]

    def account(self):
        return etf_grid_account.run(self.plan,self.packet,self.values,None,self.values[:,0],self.folds)

    def choose(self, index, case):
        fold = self.folds[index]
        winner = fold["candidates"][case]
        winner["wealth"] = 1000000
        fold["winner"] = winner

    def test_unchanged_rule_matches_engine_including_delay(self):
        self.choose(0,0)
        self.choose(1,0)
        actual = self.account()
        expected = archive_strategy.simulate(self.days,self.plan["symbols"],self.values,self.spec,
            None,self.values[:,0],window=(self.folds[0]["test_start"],self.days[-1]))
        self.assertEqual(actual["accounts"], expected["accounts"])
        self.assertEqual(actual["wealth"], expected["wealth"])
        self.assertEqual(actual["switches"],0)

    def test_year_boundary_marks_old_assets_through_fill(self):
        self.choose(0,0)
        self.choose(1,5)
        self.plan["builder"] = dict(entry="none",period=50,volatility_target=0,exit_drawdown=0)
        # Old 63-session winner AAA, new 252-session winner BBB.
        self.values[:] = 0
        end = self.days.index(self.folds[1]["train_end"])
        self.values[end-100,1] = .5
        self.values[end-40,0] = .1
        self.values[end:end+2,0] = .1
        account = self.account()
        switch, = [r for r in account["rebalances"] if r["switched"]]
        self.assertEqual(switch["decision"],self.days[end])
        self.assertEqual(switch["fill"],self.days[end+2])
        path = account["wealth"]["strategy"]
        i = account["days"].index(switch["decision"])
        self.assertAlmostEqual(path[i+1],path[i]*1.1)
        expected = path[i]*1.21*(1-.0005)/(1+.0005)
        self.assertAlmostEqual(path[i+2],expected)
        self.assertAlmostEqual(account["switch_fill_fees"],path[i]*1.21-expected)
        self.assertEqual(account["fills"],16)

    def test_block_wrong_winner_or_holdout(self):
        self.choose(0,0)
        self.folds[0]["winner"] = self.folds[0]["candidates"][1]
        with self.assertRaises(ValueError):
            self.account()
        self.choose(0,0)
        self.plan["end"] = "2021-01-04"
        with self.assertRaises(ValueError):
            self.account()
