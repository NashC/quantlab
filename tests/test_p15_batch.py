import unittest
from quantlab.p15_batch import PAIRS, RULES, account, combine, select


class Batch(unittest.TestCase):
    def test_six_rules_and_15_pairings(self):
        self.assertEqual((len(set(RULES)),len(set(PAIRS))), (6,15))
        pool = [(3,"C",1.,.1),(1,"A",1.,.2),(2,"B",-.5,.3)]
        for rule,key in zip(RULES[:3],[1,2,3]):
            self.assertEqual(select(pool,rule,1),[(key,chr(64+key),3)])
        for rule in RULES[3:]:
            self.assertEqual(len(select(pool,rule,1)),3)

    def test_gross_replacement_and_terminal_mark(self):
        days = ["2019-01-02","2019-06-03","2019-12-30"]
        packet = dict(orders={d:dict(ids={k:k},weights={k:1.}) for d,k in zip(days,["X","Y"])},
                      values={"X":{1:.1},"Y":{2:-.05}})
        a = account(days,packet,5)
        entry = 1/1.0005
        after = entry*1.1*(1-.0005)/1.0005
        self.assertAlmostEqual(a["nav"],after*.95)
        self.assertAlmostEqual(a["fees"],1-entry+entry*1.1-after)
        self.assertAlmostEqual(a["drawdown"],.05)

    def test_blocked_keeps_both_reasons_without_metrics(self):
        plan = dict(rule="momentum_63",control="equal")
        r = combine(plan,dict(reason="entry"),dict(reason="exit"))
        self.assertEqual(r["accounts"],[])
        self.assertIn("entry",r["reason"])
        self.assertIn("exit",r["reason"])

    def test_schedule_identity_ignores_direction_not_venue(self):
        p = dict(rule="risk_parity",control="equal",market="AS",asset="ETF",currency="EUR",bp=5,end=2018)
        a,b = (dict(key=k,account={}) for k in ("a","b"))
        self.assertEqual(combine(p,a,b)["key"],combine(p,b,a)["key"])
        self.assertNotEqual(combine(p,a,b)["key"],combine(dict(p,market="BR"),b,a)["key"])
        self.assertTrue(combine(p,a,a)["same"])

    def test_invalid_scope_and_invalid_marks_fail_closed(self):
        days = ["2020-01-01","2020-01-02"]
        packet = dict(orders={days[0]:dict(ids={"a":"A"},weights={"a":1})},
                      values={"a":{1:0.}})
        for bad in (-1,101,True,float("nan")):
            with self.assertRaises(ValueError):
                account(days,packet,bad)
        for bad in (-1., float("inf"),float("nan")):
            packet["values"]["a"][1] = bad
            with self.assertRaises(ValueError):
                account(days,packet,5)
        for rule,cap in [("unavailable",3),("momentum_63",0)]:
            with self.assertRaises(ValueError):
                select([],rule,cap)
