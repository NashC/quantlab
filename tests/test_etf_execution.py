"""The old holdings earn returns through the switching close."""
from unittest import TestCase

import numpy as np

from quantlab.etf_execution import execute


class ExecutionTests(TestCase):
    def setUp(self):
        self.days = ["2021-12-31","2022-01-03","2022-12-30","2023-01-03","2023-12-29"]
        self.returns = np.array([[.90,.1,0.],[.20,0,.02],[.10,.99,.01],[.30,-.20,.03]])
        self.orders = {"A":{1:np.array([1.,0,0]),3:np.array([1.,0,0])},
                       "B":{1:np.array([0.,.5,0]),3:np.array([0.,.5,0])}}
        self.folds = [dict(year=2022,winner="A"),dict(year=2023,winner="B")]

    def run_case(self,fee=0,bil=2):
        return execute(self.days,self.returns,self.returns[:,0],self.orders,self.folds,fee,bil)

    def test_return_at_switch_belongs_to_old_holdings(self):
        result = self.run_case()
        self.assertEqual(result["switches"],1)
        a = result["accounts"]
        self.assertAlmostEqual(a["cash"]["ending_wealth"],10000*1.2*1.1*.9)
        self.assertAlmostEqual(a["bil"]["ending_wealth"],10000*1.2*1.1*.915)
        self.assertAlmostEqual(a["cash"]["annual"]["2023"],1.1*.9-1)
        self.assertAlmostEqual(a["spy"]["ending_wealth"],10000*1.2*1.1*1.3)

    def test_switch_costs_and_absent_bill(self):
        result = self.run_case(5,None)
        self.assertNotIn("bil", result["accounts"])
        rate = .0005
        before = 10000/(1+rate)*1.2*1.1
        net = before*(1-rate)/(1+.5*rate)
        self.assertAlmostEqual(result["accounts"]["cash"]["ending_wealth"],net*.9)

    def test_no_invented_fill_or_test_period(self):
        self.orders["B"].pop(3)
        with self.assertRaises(ValueError):
            self.run_case()
        self.folds = []
        self.assertIsNone(self.run_case())

    def test_reject_partial_ledger_and_misaligned_dates(self):
        self.orders["A"][2] = self.orders["A"][1]
        with self.assertRaisesRegex(ValueError,"Inconsistent"):
            self.run_case()
        del self.orders["A"][2]
        self.folds.append(dict(year=2024,winner="A"))
        with self.assertRaisesRegex(ValueError,"Missing annual"):
            self.run_case()
        self.folds.pop()
        self.returns = self.returns[:-1]
        with self.assertRaisesRegex(ValueError,"Misaligned"):
            self.run_case()
