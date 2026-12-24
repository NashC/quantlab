from base64 import b64decode
from unittest import TestCase
import numpy as np
from quantlab.etf_impact import inputs


class ImpactTests(TestCase):
    def setUp(self):
        self.days=["2020-12-24","2020-12-28","2020-12-29","2020-12-30","2020-12-31"]
        self.result=dict(days=self.days[1:4],wealth=dict(strategy=[10000]*3),fills=1,
                         accounts=dict(strategy=dict(cost=0)),rebalances=[
                             dict(fill=self.days[2],positions=[dict(symbol="A",weight=1,trade=10000)])])
        self.values=np.array([[.11,.21],[.12,.22],[.13,.23],[.14,.24]])

    def report(self):
        return inputs(dict(symbols=["A","B"],settings=dict(fee_bp=0)),dict(days=self.days),
                      self.values,self.result)

    def test_only_post_entry_returns_inside_window(self):
        report=self.report()
        self.assertEqual(report["turnover"],[[1,10000]])
        self.assertEqual([np.frombuffer(b64decode(d),dtype="<f8").tolist()
                          for d in report["columns"]],[[.13],[.23]])

    def test_reject_shifted_session_or_inconsistent_charges(self):
        self.result["accounts"]["strategy"]["cost"]=1
        with self.assertRaises(ValueError):
            self.report()
        self.result["accounts"]["strategy"]["cost"]=0
        self.result["days"][1]="2020-12-27"
        with self.assertRaises(ValueError):
            self.report()

    def test_incomplete_records_or_holdout_fail(self):
        self.result["fills"]=2
        with self.assertRaises(ValueError):
            self.report()
        self.result["fills"]=1
        self.result["days"][-1]="2021-01-04"
        with self.assertRaises(ValueError):
            self.report()
