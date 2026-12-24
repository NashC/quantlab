from datetime import date,timedelta
from math import sqrt
from unittest import TestCase
from quantlab.etf_relative_risk import compare


class RelativeRiskTests(TestCase):
    def account(self, path):
        days = [(date(2019,1,1)+timedelta(days=i)).isoformat() for i in range(len(path))]
        wealth = dict(strategy=path, reset=[10000.]*len(path))
        return dict(days=days,wealth=wealth,accounts={k:dict(ending_wealth=v[-1],cagr=0,
                    max_drawdown=0,cost=0,turnover=0) for k,v in wealth.items()})

    def test_unmatched_baselines_and_signed_fees(self):
        account=self.account([10000,11000,11000])
        account["accounts"]["reset"]["cost"]=4.
        self.assertEqual(compare(account,5)[1]["fee_gap"],-4.)
        del account["wealth"]["reset"]
        with self.assertRaises(ValueError):
            compare(account,5)

    def test_active_sample_volatility_and_ratio(self):
        strategy,reset = compare(self.account([10000,11000,11000]),5)
        self.assertIsNone(strategy["information_ratio"])
        self.assertAlmostEqual(reset["tracking_error"],.1*sqrt(126))
        self.assertAlmostEqual(reset["information_ratio"],sqrt(126))
        self.assertNotIn("worst_gap",reset)

    def test_full_rolling_intervals_and_unchanged_benchmark(self):
        sample = self.account([10000]*64+[8000])
        row = compare(sample,5)[1]
        self.assertEqual((row["lagging"],row["windows"]),(1,2))
        self.assertEqual(row["worst_start"],sample["days"][1])
        self.assertAlmostEqual(row["worst_gap"],-.2)
        sample["days"][-1]="2021-01-04"
        with self.assertRaises(ValueError):
            compare(sample,5)
