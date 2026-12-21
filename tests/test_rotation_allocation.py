from decimal import Decimal as D
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from quantlab import rotation_allocation as sizing


class RotationAllocationTests(TestCase):
    def setUp(self):
        self.spec = dict(symbols=["AAA", "BBB", "CCC", "DDD"], equities=["AAA", "BBB"],
                         top_n=3, equity_cap_pct=100, lookback=63, allocation="risk_parity")
        self.selected = self.spec["symbols"][:3]
        x = np.arange(254)
        # A and B comove. C has independent variation.
        self.values = np.array([100 + x%7, 100 + 2*(x%7) + x%3, 100 + x%5]).T
        self.panel = {s: [dict(total_index=str(v)) for v in series]
                      for s, series in zip(self.selected, self.values.T)}
        self.panel.update(BIL=[], DDD=[])

    def compute(self, **kwargs):
        return sizing.weights(self.panel, self.selected, 253, dict(self.spec, **kwargs))

    def test_risk_budgets_and_causality(self):
        for n in (63,126,252):
            values = self.values[252-n:253]
            cov = np.cov(values[1:]/values[:-1]-1, rowvar=False)
            regularized = .8*cov + .2*np.diag(cov.diagonal())
            for method in ("inverse_volatility", "risk_parity"):
                w = self.compute(lookback=n, allocation=method)
                self.assertEqual(sum(w.values()), 1)
                self.assertEqual(w["DDD"], 0)
                self.assertEqual(w["BIL"], 0)
                vector = np.array([float(w[k]) for k in self.selected])
                risk = vector*(regularized @ vector if method == "risk_parity" else np.sqrt(cov.diagonal()))
                np.testing.assert_allclose(risk/risk.sum(), [1/3]*3, atol=1e-12, rtol=0)
                with patch.dict(self.panel["AAA"][253], total_index="900"):
                    self.assertEqual(self.compute(lookback=n, allocation=method), w)

    def test_independent_sizing_detects_reallocation(self):
        from fractions import Fraction
        from quantlab.rotation_audit import _audit_sizing
        factors = {s: [Fraction(int(b), int(a)) for a, b in zip(v, v[1:])]
                   for s, v in zip(self.selected, self.values.T)}
        for method in ("risk_parity", "inverse_volatility"):
            spec = dict(self.spec, allocation=method, equity_cap_pct=40)
            actual = self.compute(**spec)
            _audit_sizing(actual, spec, factors, self.selected, 189, 252)
            with self.assertRaisesRegex(ValueError, "Independent sizing mismatch"):
                moved = dict(actual, DDD=D("1e-15"), CCC=actual["CCC"]-D("1e-15"))
                _audit_sizing(moved, spec, factors, self.selected, 189, 252)
            actual["CCC"] -= D(".01")
            actual["BIL"] += D(".01")
            with self.assertRaisesRegex(ValueError, "Independent sizing mismatch"):
                _audit_sizing(actual, spec, factors, self.selected, 189, 252)

    def test_caps_and_remainder(self):
        unbound = self.compute()
        capped = self.compute(equity_cap_pct=25)
        self.assertEqual(capped["AAA"]+capped["BBB"], D(".25"))
        self.assertEqual(capped["CCC"], unbound["CCC"])
        self.assertEqual(capped["BIL"], D(".75")-unbound["CCC"])
        self.assertLess(abs(unbound["BBB"]*capped["AAA"] - unbound["AAA"]*capped["BBB"]), D("1e-23"))
        zero = self.compute(equity_cap_pct=0)
        self.assertEqual(zero["AAA"]+zero["BBB"], 0)
        self.assertEqual(sum(zero.values()), 1)

    def test_singular_and_degenerate_windows(self):
        self.panel["BBB"] = self.panel["AAA"]
        self.panel["CCC"] = self.panel["AAA"]
        self.assertEqual(sum(self.compute().values()), 1)
        self.panel["AAA"] = [dict(total_index="100")]*254
        for method in ("risk_parity","inverse_volatility"):
            with self.assertRaisesRegex(ValueError, "Zero variance"):
                self.compute(allocation=method)
        with self.assertRaises(ValueError):
            sizing.weights(self.panel, self.selected, 63, self.spec)
