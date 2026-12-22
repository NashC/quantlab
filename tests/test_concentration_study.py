import unittest
import numpy as np

from quantlab import concentration_study as study
from quantlab import economic_groups as econ
from quantlab import rolling_universe as roll


def row(code,objective=None):
    return dict(code=code,name=code,objective=objective)


class ConcentrationStudy(unittest.TestCase):
    def setUp(self):
        self.rows = [row("TSLL"),row("TSLT",2),row("TSLR",2),row("TSL",1.25),
                     row("TQQQ",3),row("SQQQ",-3)]+[row(str(i)) for i in range(25)]

    def test_weights(self):
        ids = range(len(self.rows))
        base = study.allocate(ids,self.rows,"2025-02-03","base")
        self.assertAlmostEqual(study.concentration(base)[1],.3625)
        unique = study.allocate(ids,self.rows,"2025-02-03","unique")
        self.assertEqual(len(unique),20)
        self.assertEqual(set(unique)&set(range(6)),{0,4})
        for cap in (5,10,15):
            targets = study.allocate(ids,self.rows,"2025-02-03",f"gross{cap:02d}")
            self.assertAlmostEqual(sum(v[0] for v in targets.values()),1.)
            self.assertAlmostEqual(study.concentration(targets)[1],cap/100)
            self.assertAlmostEqual(targets[4][0],cap/300)
            self.assertNotIn(5,targets)
        with self.assertRaises(ValueError):
            study.allocate(range(6),self.rows,"2025-02-03","unique")

    def test_dated_leverage(self):
        for code,before,after,x,y in [
                ("TSLL","2024-04-01","2024-04-02",1.5,2),
                ("FBL","2024-01-19","2024-01-22",1.5,2),
                ("DUST","2020-03-31","2020-04-01",3,2)]:
            self.assertEqual(econ.multiple(row(code),before),(x,"dated"))
            self.assertEqual(econ.multiple(row(code),after),(y,"dated"))
        self.assertEqual(econ.multiple(row("unknown"),"2019-01-01"),(1.,"assumed"))

    def test_prior_information(self):
        self.assertFalse(econ.eligible("IBTD","2016-04-01","2017-03-31","2017-04-03"))
        self.assertTrue(econ.eligible("XBTF","2022-12-30","2023-12-29","2024-01-02"))
        self.assertFalse(econ.eligible("XBTF","2023-01-30","2024-01-31","2024-02-01"))
        data = dict(ret=np.zeros((254,2)))
        data["ret"][251,1] = .05
        data["ret"][252,0] = 10
        picks = study.benchmark([],["A","B"],data,[253],["A","B"],1)
        self.assertEqual(list(picks[253]),[1])

    def test_unpriced_sale(self):
        days = ["2024-12-02","2025-01-02","2025-01-03","2025-01-06"]
        data = dict(close=np.array([[1.,1.],[np.nan,1.],[np.nan,1.],[2.,1.]]))
        targets = {0:{0:(1.,)},1:{1:(1.,)}}
        actual,delays = study.execution_dates(days,["A","B"],data,targets,targets)
        self.assertEqual(list(actual),[0,3])
        self.assertEqual(delays,[[days[1],days[3]]])
        self.assertEqual(actual[3],targets[1])
        data["close"][3,0] = np.nan
        with self.assertRaises(ValueError):
            study.execution_dates(days,["A","B"],data,targets,targets)

    def test_announced_sale(self):
        days = ["2024-01-02","2024-01-30","2024-02-01"]
        data = dict(close=np.array([[1.],[1.1],[np.nan]]),ret=np.array([[.1],[np.nan]]))
        book = []
        result,_ = roll.replay(days,["XBTF"],data,{0:(None,[0])},{"top_n":1,"fee_bp":5},{},
                               ledger=book,sales=econ.CLOSURES)
        self.assertAlmostEqual(result["ending_wealth"],10000/1.0005*1.1*.9995)
        self.assertAlmostEqual(10000+sum(v for _,_,v in book),result["ending_wealth"])
        with self.assertRaises(ValueError):
            roll.replay(days,["XBTF"],data,{0:(None,[0])},{"fee_bp":5},{},allocations={0:{0:(.8,)}})
