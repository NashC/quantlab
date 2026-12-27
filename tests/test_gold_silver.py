from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quantlab.gold_lab import leg,validate
from quantlab.gold_silver import inputs


class TierTests(unittest.TestCase):
    def setUp(self):
        self.days=["2019-12-31","2020-01-02","2020-01-03","2020-01-06","2020-01-07"]
        self.p=dict(tier="silver",market="US",asset="ETF",currency="USD",count=1,
                    rule="momentum_63",control="equal",start=2020,end=2020,
                    frequency="monthly",estimate=False,bp=5,unique=True,members=False,symbols="")
        self.scope=dict(last={"7":4},days=self.days,choices=[["ETF","USD"]])
        self.meta={"markets":{"US":self.scope}}
        self.data=defaultdict(dict,{7:{1:(0,10),3:(0,10),4:(0,10)}})
        self.selected={1:[(7,"ABC",1)],3:[(7,"ABC",1)]}

    def run_leg(self,fills=(1,)):
        return leg(self.selected,"momentum_63",self.p,self.scope,list(fills),4,self.data,{},
                   mark_returns={(7,i):.05 for i in range(1,5)})

    def test_international_requires_a_distinct_opt_in(self):
        meta={"markets":{"KO":self.scope}}
        p=dict(self.p,market="KO",international=True)
        validate(p,meta)
        for bad in (dict(p,international=False),dict(p,unique=False),dict(p,estimate=True),
                    {k:v for k,v in p.items() if k!="tier"}):
            with self.assertRaises(ValueError):
                validate(bad,meta)
        with self.assertRaises(ValueError):
            validate(dict(self.p,international=True),self.meta)

    def test_explicit_opt_in(self):
        validate(self.p,self.meta)
        for field,value in [("tier","bronze"),("unique",False),("estimate",True),("market","KO")]:
            with self.assertRaises(ValueError):
                validate(self.p|{field:value},self.meta)
        del self.p["tier"]
        validate(self.p,self.meta)

    def test_no_double_count_or_credit_on_entry(self):
        result=self.run_leg()
        self.assertEqual(result["used_marks"],[(7,"ABC",2)])
        self.assertEqual(result["values"]["7"],{0:0,1:.05,2:0,3:0})

    def test_strict_boundaries(self):
        for idx,fills in [(1,[1]),(3,[1,3]),(4,[1])]:
            px=self.data[7].pop(idx)
            self.assertEqual(self.run_leg(fills)["blocker"]["kind"],"execution")
            self.data[7][idx]=px

    def test_ended_position_and_invalid_strict_bar(self):
        self.scope["last"]["7"]=1
        self.assertEqual(self.run_leg()["blocker"]["kind"],"exit")
        self.scope["last"]["7"]=4
        self.data[7][2]=(None,10)
        self.assertEqual(self.run_leg()["blocker"]["kind"],"mark")

    def test_wrong_snapshot(self):
        with TemporaryDirectory() as folder,self.assertRaises(ValueError):
            inputs(Path(folder),"wrong")
