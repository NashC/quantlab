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
