from unittest import TestCase
from quantlab.gold_requalify import bridge, conflict_dates


class CalendarRepair(TestCase):
    def test_only_traded_gap_after_strict_close(self):
        a=(10,5,50,9,False,False,0)
        b=(11,5.5,30,3,False,False,None)
        self.assertAlmostEqual(bridge(a,b),.1)
        for i,value in [(0,0),(1,5.3),(2,0),(3,9),(4,True),(5,True),(1,float("nan"))]:
            with self.subTest(field=i):
                self.assertIsNone(bridge(a,b[:i]+(value,)+b[i+1:]))
        self.assertIsNone(bridge(None,b))
        self.assertIsNone(bridge(b,b))
        self.assertIsNone(bridge(a,(20,10,30,3,False,False,None)))

    def test_conflict_only_from_first_bad_day(self):
        days=["2020-01-10","2020-01-13","2020-01-14","2020-03-17"]
        self.assertEqual(conflict_dates(days,{days[1],days[3]},
                         {1:{0,1,3},2:{0,2},3:{0,3}}),{1:1,3:3})
