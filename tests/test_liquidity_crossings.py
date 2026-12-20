from decimal import Decimal as D, localcontext
import unittest

from quantlab import liquidity_crossings as model


class CrossingTests(unittest.TestCase):
    def test_signs_ties_and_multiple_intervals(self):
        self.assertEqual(model._crossings(lambda x: D(0)), [])
        self.assertEqual(model._crossings(lambda x: D(x-100)**2), [])
        self.assertEqual(model._crossings(lambda x: D(x-100)), [["1.00","1.00"]])
        self.assertEqual(model._crossings(lambda x: (x-D("74.2"))*(x-D("1217.8"))),
                         [["0.74","0.75"],["12.17","12.18"]])

    def test_buy_changes_to_sale(self):
        with localcontext(prec=75):
            held = (D("0.49999"),D("0.00001"),D("0.5"))
            target = (D("0.5"),D("0.5"),D(0))
            rate = D("0.003")
            net = model._net(held,target,rate)
            self.assertLess(net/2,held[0])
            self.assertEqual(net,1-rate*D("0.99998"))

    def test_last_warmup_and_first_scored_close(self):
        dates = dict(a=0,b=1,c=2,d=3,e=4)
        levels = dict(X=list(map(D,"12488")),Y=list(map(D,"11112")))
        x,y = dict(X=D(1), Y=D(0)),dict(X=D(0), Y=D(1))
        with localcontext(prec=75):
            curve = model._curve(dates,levels,2,({"a":y,"b":x,"d":y},{"a","b","d"}))
            self.assertEqual(curve(0),4)
            rate = D(".0015")
            self.assertAlmostEqual(curve(1500),4*(1-rate)/(1+rate),places=60)
