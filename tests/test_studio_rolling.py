from decimal import Decimal as D
from fractions import Fraction
from unittest import TestCase

import numpy as np

from quantlab import studio_rolling as rolling


class RollingTests(TestCase):
    def setUp(self):
        self.spec = dict(symbols=["AAA","BBB","CCC"], equities=["AAA"], top_n=2,
                         lookback=63, equity_cap_pct=100, allocation="minimum_variance")
        self.panel = {}
        self.factors = {}
        for j,name in enumerate([*self.spec["symbols"],"BIL"],1):
            daily = .01/j*np.sin(np.arange(63)*j*2*np.pi/63)
            levels = np.r_[1, np.cumprod(1+np.tile(daily,5))]
            self.panel[name] = [dict(total_index=str(float(v))) for v in levels]
            self.factors[name] = [Fraction(float(b))/Fraction(float(a))
                                  for a,b in zip(levels,levels[1:])]

    def compute(self, names=("BBB","AAA"), index=253, **opts):
        spec = dict(self.spec,top_n=len(names),**opts)
        w = rolling.weights(self.panel,names,index,spec)
        rolling.audit(w,spec,self.factors,names,index-spec["lookback"]-1,index-1)
        return w

    def test_rolling_lag_subset_and_reestimation(self):
        # Two orthogonal series in a 4:1 variance ratio.
        for n in (63,126,252):
            expected = self.compute(lookback=n)
            self.assertEqual(expected,dict(AAA=D(".2"),BBB=D(".8"),CCC=D(0),BIL=D(0)))
        self.assertEqual(self.compute(["AAA","BBB","CCC"])["CCC"],D("0.642857142857"))
        self.panel["AAA"][253]["total_index"]="1.1"
        self.assertEqual(self.compute(),expected)
        a=Fraction(self.panel["AAA"][252]["total_index"])
        self.factors["AAA"][252]=Fraction("1.1")/a
        self.assertLess(self.compute(index=254)["AAA"],D(".1"))

    def test_constraints_and_reserve(self):
        self.assertEqual(self.compute(equity_cap_pct=10)["AAA"],D(".1"))
        self.assertEqual(self.compute(["AAA"],equity_cap_pct=0)["BIL"],1)
        self.assertEqual(self.compute(["AAA"],equity_cap_pct=70)["AAA"],D(".7"))
        self.assertEqual(self.compute(["BBB"])["BBB"],1)
        for cap in (0,10,70,100):
            w=self.compute(equities=["AAA","BBB"],equity_cap_pct=cap)
            self.assertEqual(w["BIL"],1-D(cap)/100)

    def test_bad_raw_factor_and_duplicate_selection(self):
        w = self.compute()
        with self.assertRaisesRegex(ValueError, "selection"):
            rolling.audit(w,self.spec,self.factors,["AAA","AAA"],189,252)
        self.factors["BBB"][200] = Fraction(0)
        with self.assertRaisesRegex(ValueError, "growth factors"):
            rolling.audit(w,self.spec,self.factors,["AAA","BBB"],189,252)

    def test_tampering(self):
        w=self.compute()
        w.update(AAA=D(".5"),BBB=D(".5"))
        with self.assertRaisesRegex(ValueError,"minimum variance mismatch"):
            rolling.audit(w,self.spec,self.factors,["AAA","BBB"],189,252)
        with self.assertRaises(ValueError):
            self.compute(index=63)
        for row in self.panel["AAA"]:
            row["total_index"]="1"
        with self.assertRaisesRegex(ValueError,"Unstable"):
            self.compute()
        self.assertEqual(self.compute(equity_cap_pct=0)["BBB"],1)
