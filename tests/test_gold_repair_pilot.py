from decimal import Decimal as D
import unittest

from quantlab.gold_b3_paths import bridge
from quantlab.gold_cash_conventions import reconcile
from quantlab.gold_eligibility_queue import segment


class RepairPilotTests(unittest.TestCase):
    def test_both_sides_and_action_veto(self):
        start,end=(100,50),(104,52)
        reason,moves=bridge(start,end,[102],False)
        self.assertEqual(reason,"reconstructed")
        self.assertAlmostEqual((1+moves[0])*(1+moves[1]),1.04)
        self.assertEqual(bridge(start,end,[102],True)[1],[])
        self.assertEqual(bridge(start,None,[102],False)[1],[])
        self.assertEqual(bridge(start,end,[120],False)[0],"extreme")
        self.assertEqual(bridge(start,(104,51),[102],False)[0],"basis")

    def test_dividend_convention_remains_review(self):
        x=reconcile(D(".91"),D(90)/99,[(D(100),D(90),D(1))])
        self.assertTrue(x["explained"] and x["issuer_review"])
        self.assertFalse(reconcile(D(1),D(1),[])["explained"])
        with self.assertRaises(ValueError):
            reconcile(D(1),D(1),[(1,2,1)])

    def test_korean_feeds(self):
        self.assertEqual(segment("KQ","Common Stock"),"KOSDAQ")
        self.assertNotEqual(segment("KO","Common Stock"),segment("KO","ETF"))
        with self.assertRaises(KeyError):
            segment("KQ","ETF")
