import unittest
from collections import defaultdict

from quantlab.gold_lab import leg, schedule, validate


class HistoricalExecution(unittest.TestCase):
    def setUp(self):
        self.days = ["2020-01-31", "2020-02-03", "2020-02-04", "2020-02-05"]
        self.selected = {1:[(42,"AAA",2)]}
        self.plan = {"count":1, "estimate":False}
        self.scope = {"last":{"42":1}, "days":self.days}
        self.data = defaultdict(dict, {42:{1:(.3,10.)}})
        self.event = dict(last=self.days[1],effective=self.days[2],price=10.,cash=12.,
                          code="AAA",source="test")

    def replay(self):
        return leg(self.selected,"momentum_63",self.plan,self.scope,[1],3,self.data,{"42":self.event})

    def test_flexible_uses_only_the_lagged_count(self):
        self.plan.update(count=3, flexible=True)
        self.assertIn("Only 1", self.replay()["reason"])
        self.selected[1] = [(42,"AAA",1)]
        self.assertEqual(self.replay()["blocker"]["kind"], "exit")
        self.data[42].update({2:(.1,11.),3:(0,11.)})
        self.assertIn("orders", self.replay())
        self.selected[1] = []
        self.assertIn("Only 0", self.replay()["reason"])

    def test_missing_execution_never_substitutes(self):
        self.data.clear()
        self.assertIn("entry",self.replay()["reason"])

    def test_entry_does_not_earn_fill_return(self):
        self.data[42].update({2:(.1,11.),3:(0,11.)})
        self.assertEqual(self.replay()["values"]["42"],{0:0,1:.1,2:0})

    def test_estimates_require_opt_in_matching_terms_and_terminal_evidence(self):
        self.assertIn("Unresolved exit",self.replay()["reason"])
        self.plan["estimate"] = True
        self.assertEqual(self.replay()["events"][0]["cash"],12.)
        for field, bad in [("effective",self.days[3]),("price",11.),("code","BBB")]:
            value = self.event[field]
            self.event[field] = bad
            self.assertIn("Unresolved exit",self.replay()["reason"])
            self.event[field] = value
        self.scope["last"]["42"] = 3
        self.assertIn("while held",self.replay()["reason"])

    def test_no_trade_after_missing_sale(self):
        self.scope["last"]["42"] = 3
        self.data[42][2] = (.1,11)
        self.selected[3] = [(43,"BBB",1)]
        result = leg(self.selected,"momentum_63",self.plan,self.scope,[1,3],3,self.data,{})
        self.assertIn("selling",result["reason"])

    def test_first_blocker_follows_time_not_ticker_order(self):
        self.plan["count"] = 2
        self.data[42][2] = (.1, 11)
        self.selected[1].append((43,"BBB",2))
        self.data[43][1] = (.2, 10)
        self.scope["last"].update({"42":3,"43":3})
        self.assertEqual(self.replay()["blocker"], dict(code="BBB",day=self.days[2],kind="mark",id=43))
        self.data[43].clear()
        self.assertEqual(self.replay()["blocker"]["kind"], "execution")

    def test_quarterly_cannot_hide_missing_calendar_month(self):
        days = ["2019-12-31"]+[f"2020-{i:02}-01" for i in range(1,13) if i!=5]
        with self.assertRaises(ValueError):
            schedule(days,dict(start=2020,end=2020,frequency="quarterly"))

    def test_schedule_requires_all_months(self):
        with self.assertRaises(ValueError):
            schedule(self.days,dict(start=2020,end=2020,frequency="monthly"))
        with self.assertRaises(ValueError):
            validate({"start":2021},{})

    def test_nonfinite_and_nonpositive_marks_block(self):
        for value in [float("nan"),float("inf"),0,-1,None]:
            self.data[42][1]=(0,value)
            self.assertEqual(self.replay()["blocker"]["kind"],"execution")
        self.data[42][1]=(0,10.)
        for value in [float("nan"),float("inf"),-1,-2,None]:
            self.data[42][2]=(value,10.)
            self.assertEqual(self.replay()["blocker"]["kind"],"mark")
