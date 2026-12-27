import unittest

from quantlab.breadth_pilot import replay


class BreadthTests(unittest.TestCase):
    def test_empty_and_unpriced_do_not_shrink(self):
        bars = {1:{0:0.,1:0.},2:{}}
        self.assertEqual(replay({0:[]},1,bars,{},5)["block"],"empty")
        self.assertEqual(replay({0:[1,2]},1,bars,{(2,0):0.},5)["block"],"entry")

    def test_missing_sale_or_final_price_stays_blocked(self):
        for basket in ({0:[1]}, {0:[1],2:[2]}):
            bars = {1:{0:0.,1:.03},2:{2:0.,3:.01}}
            self.assertEqual(replay(basket,3,bars,{(1,2):0.,(1,3):0.},5)["block"],"missing")

    def test_variable_size_rebalance_after_cash(self):
        bars = {1:{0:0.,2:0.,3:.1},2:{0:0.,1:0.,2:0.}}
        result = replay({0:[1,2],2:[1]},3,bars,{(1,1):.2},0)
        self.assertAlmostEqual(result["nav"],1.21)
        self.assertAlmostEqual(result["turnover"],.5/1.1)

    def test_net_cost_on_shrink_and_no_liquidation(self):
        bars = {1:{0:0.,1:0.,2:0.},2:{0:0.,1:0.}}
        result = replay({0:[1,2],1:[1]},2,bars,{},5)
        self.assertAlmostEqual(result["nav"],1/1.0005**2)
        self.assertAlmostEqual(result["fees"],1-result["nav"])

    def test_rejects_conflicting_and_nonfinite_marks(self):
        for cash in ({(1,1):0.}, {(1,1):float("nan")}):
            with self.assertRaises(ValueError):
                replay({0:[1]},2,{1:{0:0.,1:0.,2:0.}},cash,5)
        for rate in (None, -1., float("inf"), True):
            with self.assertRaises(ValueError):
                replay({0:[1]},1,{1:{0:0.,1:rate}},{},5)
