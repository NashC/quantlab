from decimal import Decimal
import unittest

from quantlab.history_events import _Ledger
from quantlab.source_crosscheck import actions, price


class SourceCrosscheck(unittest.TestCase):
    days = ["2024-01-02","2024-01-03","2024-01-04"]

    def test_close_boundary(self):
        results = price(self.days,dict.fromkeys(self.days,Decimal("10")),
                        dict(zip(self.days,map(Decimal,("10","10.005","10.0051")))))
        self.assertEqual((results["checked"],results["matched"],results["exact"]),(3,2,1))
        self.assertEqual(results["conflicts"][0]["date"],self.days[-1])
        self.assertFalse(results["complete"])

    def test_bad_or_absent_close(self):
        result = price(self.days,{self.days[0]:None,self.days[1]:Decimal(0)}, {})
        self.assertFalse(result["complete"])
        self.assertEqual(result["checked"],0)
        self.assertEqual(result["missing_reference"],self.days)
        self.assertEqual(result["missing_archive"],self.days)

    def test_absence_needs_a_covered_interval(self):
        self.assertFalse(actions(self.days,{},None)["complete"])
        record = _Ledger(self.days[0],self.days[1],"a"*64,{})
        result = actions(self.days,{self.days[2]:Decimal("2")},record)
        self.assertFalse(result["complete"])
        self.assertEqual(result["unverified_events"],[self.days[2]])
        self.assertEqual(result["conflicts"],[])

    def test_action_union_and_precision(self):
        record = _Ledger(self.days[0],self.days[-1],"a"*64,
                         {self.days[0]:"2.00",self.days[1]:"1"})
        result = actions(self.days,{self.days[0]:Decimal(2),self.days[2]:Decimal("0.5")},record)
        self.assertEqual(result["checked"],3)
        self.assertEqual(result["matched"],1)
        self.assertEqual(len(result["conflicts"]),2)
        self.assertFalse(result["complete"])

    def test_provisional_is_not_final(self):
        record = _Ledger(self.days[0],self.days[-1],"a"*64,{},review=True)
        self.assertFalse(actions(self.days,{},record)["complete"])
        record = _Ledger(self.days[0],self.days[-1],"a"*64,{})
        self.assertTrue(actions(self.days,{},record)["complete"])

    def test_reference_event_between_sessions(self):
        days = ["2024-01-05","2024-01-08"]
        ledger = _Ledger(days[0],days[1],"a"*64,{"2024-01-07":"1.00"})
        result = actions(days,{},ledger)
        self.assertEqual(result["off_calendar"],["2024-01-07"])
        self.assertFalse(result["complete"])
