import unittest

from quantlab.gold_market_actions import classify


class MarketActionsTests(unittest.TestCase):
    def test_cash_conventions(self):
        for adj,label in [(91,"cash added"),(90/.99,"reinvestment"),(90,"basis review")]:
            self.assertEqual(classify("cash",1,False,1,3,100,100,90,adj),label)
        self.assertEqual(classify("cash",1,True,1,3,100,100,90,91),"unit review")

    def test_split_and_missing_prices(self):
        self.assertEqual(classify("split",2,False,1,3,100,50,50,50),"ratio reflected")
        self.assertEqual(classify("split",2,False,1,3,None,50,50,50),"missing or ambiguous prices")
        self.assertEqual(classify("split",2,False,1,None,100,50,50,50),"off session")

    def test_invalid_prices_cannot_look_like_repair_candidates(self):
        from quantlab.gold_exchange_check import classify as check
        for px in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                check((10,1),px)
            with self.assertRaises(ValueError):
                check((px,1),None)
        self.assertEqual(check((10,0),None),"no exchange trade")
        self.assertEqual(check((10,1),None),"strict gap with exchange trade")
