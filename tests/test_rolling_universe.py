import unittest

import numpy as np

from quantlab.archive_exits import blocked, linkage, register
from quantlab.rolling_universe import eligible, growth, replay, trade


class TestRolling(unittest.TestCase):
    def test_future_independent(self):
        series = np.zeros((6,3))
        data = {key:series.copy() for key in ("ret","discount","vendor")}
        data["ret"][0,0] = np.nan  # before the window
        data["vendor"][2,2] = .02
        for a in data.values():
            a[4:] = np.nan  # includes return ending on fill
        self.assertEqual(eligible(data,5,3).tolist(),[0,1])
        data["ret"][3,1] = np.nan
        self.assertEqual(eligible(data,5,3).tolist(),[0])
        with self.assertRaises(ValueError):
            eligible(data,3,3)

    def test_event_knowledge_and_conflict(self):
        events = {e.code:e for e in register()}
        e = events["NIB"]
        self.assertFalse(blocked(e,"2023-04-17","2023-04-18",True))
        self.assertTrue(blocked(e,"2023-04-19","2023-05-01",True))
        self.assertFalse(blocked(e,"2023-05-31","2023-06-01"))
        self.assertTrue(blocked(e,"2023-06-07","2023-06-08"))
        self.assertEqual(linkage(e,{"NIB":dict(identities=1,isin="US0000000000")}),
                         "identifier_conflict")
        self.assertFalse(blocked(events["RUSL"],"2022-03-04","2022-03-07"))

    def test_cash(self):
        marked,cash,fee,volume = trade(np.array([0.,0.]),10000.,np.array([0.,.5]),.001)
        self.assertAlmostEqual(cash,marked[1])
        self.assertAlmostEqual(fee,cash*.001)
        self.assertAlmostEqual(volume,marked[1]/10000)
        self.assertAlmostEqual(cash+marked[1]+fee,10000.)

    def test_gap(self):
        close = np.array([[10.],[np.nan],[11.]])
        data = dict(close=close,adj=close.copy(),ret=np.full((2,1),np.nan),event=np.zeros((2,1),bool))
        self.assertEqual(growth(data,0,0,2),(1.1,True))
        data["event"][1] = True
        with self.assertRaises(ValueError):
            growth(data,0,0,2)
        data["event"][1] = False
        data["adj"][2] = 12
        with self.assertRaises(ValueError):
            growth(data,0,0,2)

    def test_terminal_cash_no_stale_mark(self):
        days = ["2023-06-01","2023-06-07","2023-06-08","2023-06-14","2023-07-03"]
        data = dict(close=np.array([[32.],[35.7],[36.29],[np.nan],[np.nan]]),
                    ret=np.array([[35.7/32-1],[.2],[np.nan],[np.nan]]),event=np.zeros((4,1),bool))
        e = next(e for e in register() if e.code=="NIB")
        def run(event):
            return replay(days,["NIB"],data,{0:([0],[0])},dict(top_n=1,fee_bp=0),{"NIB":event})[0]
        self.assertAlmostEqual(run(e)["ending_wealth"],10000*35.6096/32)
        with self.assertRaises(ValueError):
            run(e._replace(terms_known="2023-07-04"))
        with self.assertRaises(ValueError):
            run(e._replace(usd=""))
