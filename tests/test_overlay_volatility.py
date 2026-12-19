import unittest
from decimal import Decimal as D
from quantlab.overlay_volatility import cap


class VolatilityTests(unittest.TestCase):
    def test_no_leverage(self):
        w = dict(BIL=D(".2"),AAA=D(".8"))
        self.assertEqual(cap(w,[D(0)]*63),w)
        with self.assertRaises(ValueError):
            cap(w,[D(0)]*62)

    def test_nonfinite_rejected(self):
        with self.assertRaises(ValueError):
            cap(dict(BIL=D(".2"),AAA=D(".8")),[D("NaN")]*63)

    def test_known_volatility(self):
        w = dict(BIL=D(".2"),AAA=D(".8"))
        t = cap(w,[D(".02"),D("-.02")]*31+[D(0)])
        self.assertAlmostEqual(float(t["AAA"]),.8*.1/(.02*252**.5))
        self.assertEqual(sum(t.values()),1)
