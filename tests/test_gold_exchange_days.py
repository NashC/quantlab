import unittest
from datetime import date
from quantlab.gold_exchange_days import annual, confirmed, SOURCES, HOLIDAYS


class TradingDays(unittest.TestCase):
    def test_regular_and_short_sessions(self):
        self.assertEqual(set(map(int,SOURCES)),set(HOLIDAYS))
        self.assertEqual(len(annual(2014)),255)
        self.assertIn("2014-12-24",annual(2014))
        self.assertNotIn("2014-05-01",annual(2014))
        with self.assertRaises(ValueError):
            annual(2015)

    def test_no_inference_from_silence(self):
        self.assertTrue(confirmed("PA",date(2014,5,1)))
        self.assertFalse(confirmed("PA",date(2015,5,1)))
        self.assertFalse(confirmed("BK",date(2020,4,13)))
        self.assertFalse(confirmed("RO",date(2014,12,24)))
        self.assertTrue(confirmed("RO",date(2015,12,24)))
        self.assertFalse(confirmed("US",date(2014,5,1)))

    def test_partial_evidence_cannot_cover_a_longer_gap(self):
        from quantlab.gold_insert_replay import classify
        self.assertEqual(classify("BK",date(2015,4,30),date(2015,5,6),[date(2015,5,4)]),"hold")
        self.assertEqual(classify("PA",date(2014,4,30),date(2014,5,2),[date(2014,5,1)]),"documented")
        with self.assertRaises(ValueError):
            classify("PA",date(2014,4,30),date(2014,5,2),[])
