import unittest
import numpy as np

from quantlab.etf_history import blocked_codes, Rules, categories, features, mandate, qualify, schedule


class ETFHistory(unittest.TestCase):
    def test_trailing_only(self):
        ix = np.arange(255)
        price = np.ones(255)*10
        good = np.ones(255, bool)
        returns = np.ones(255)*.001
        def run():
            return list(features(ix, price, price, good, returns, good, np.array([252,254])))
        before = run()
        self.assertEqual(before[0][1][:4], [10,100,253,252])
        self.assertAlmostEqual(before[0][1][4], 1.001**252-1)
        price[253] = 0
        self.assertEqual(run()[0], before[0])
        self.assertEqual(run()[1][1], [10,None,1,0,None])

    def test_gap_and_stale(self):
        ix = np.array([1,2,4])
        good = np.ones(3, bool)
        x = np.ones(3)
        rows = list(features(ix,x,x,good,x,good,np.arange(6)))
        self.assertEqual(rows[0][0], 1)
        self.assertEqual([r[1][2] for r in rows], [1,2,0,1,0])

    def test_screen_and_tie(self):
        funds = [[s,s,"NYSE","USD","directory_only","regular","Equity","US"] for s in "BAC"]
        rows = [[i,5,1e6,253,252,0,"group",""] for i in range(3)]
        self.assertEqual(qualify(rows, funds), ["duplicate","","duplicate"])
        rows[0][2] *= 2
        rows[2][-1] = "dated transition"
        self.assertEqual(qualify(rows, funds), ["","duplicate","dated transition"])
        self.assertEqual(qualify(rows, funds, Rules(region="Europe")), ["scope","scope","dated transition"])
        funds[0][4] = "quarantine"
        self.assertEqual(qualify(rows, funds), ["identity","","dated transition"])

    def test_labels(self):
        self.assertEqual(mandate("ProShares UltraPro Short QQQ"), "inverse")
        self.assertEqual(mandate("Short Term Treasury ETF"), "regular")
        self.assertEqual(mandate("Daily Bull 3X"), "leveraged")
        self.assertEqual(categories("Japan Equity ETF"), ("Equity","Asia Pacific"))

    def test_transition(self):
        edges = [("OLD","NEW","2022-03-04","2022-03-08","ref")]
        self.assertEqual(blocked_codes(edges, "2022-03-03","2022-03-04"), set())
        self.assertEqual(blocked_codes(edges, "2022-03-04","2022-03-07"), {"NEW"})
        self.assertEqual(blocked_codes(edges, "2022-03-07","2022-03-08"), {"OLD"})

    def test_calendar(self):
        days, indexes = schedule(None)
        self.assertEqual(len(indexes), 180)
        self.assertEqual(days[indexes[-1]+1], "2025-12-01")
        with self.assertRaises(ValueError):
            schedule("2025-12-25")
