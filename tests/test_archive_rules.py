from unittest import TestCase

import numpy as np

from quantlab import archive_rules as rules


def settings(**options):
    return dict(dict(sma=0, positive=False, max_volatility=0, max_drawdown=0, allocation="equal",
                     cap_pct=100, cash_pct=0, top_n=0, lookback=63, ranking="momentum",
                     min_dollar_volume=0), **options)


class RulesTests(TestCase):
    def test_strict_filter_controls(self):
        for key, bad in (("sma", 52), ("sma", False), ("positive", 1), ("max_volatility", 501),
                         ("max_drawdown", 100.0), ("cap_pct", 0), ("cash_pct", -1),
                         ("allocation", "unknown")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rules.validate(settings(**{key:bad}))
        with self.assertRaises(ValueError):
            rules.validate({})
        with self.assertRaises(ValueError):
            rules.select(np.ones((251,2)), None, settings())
        with self.assertRaises(ValueError):
            rules.select(np.zeros((252,2)), None, settings(min_dollar_volume=1))
        with self.assertRaises(ValueError):
            rules.allocate(np.full((63,1), np.nan), settings())

    def test_liquidity_then_filters_then_rank(self):
        data = np.zeros((252, 7))
        data[-1] = [.30,.03,.02,-.1,.025,.03,.03]
        data[-2,2] = .80  # Fails volatility despite strongest growth
        data[-2,4] = -.12  # Drawdown still exceeds 9%
        dollars = np.zeros_like(data)
        dollars[-63:] = 100
        dollars[-1,0] = 99
        spec = settings(top_n=2,min_dollar_volume=100,sma=50,positive=True,
                        max_volatility=30,max_drawdown=9)
        liquid, selected = rules.select(data, dollars, spec)
        np.testing.assert_array_equal(liquid, [1,2,3,4,5,6])
        np.testing.assert_array_equal(selected, [1,5])  # ticker order breaks ties
        spec["top_n"] = 7
        np.testing.assert_array_equal(rules.select(data,dollars,spec)[1], [1,5,6])
        self.assertEqual(rules.select(data,dollars*0,spec)[1].size,0)

    def test_sma_anchor_and_current_drawdown(self):
        data = np.zeros((252, 4))
        data[-200,0] = .2  # All 200 closes are equal
        data[-199,1] = .2  # Last 199 closes are higher
        data[-63,2:] = -.1
        data[-1,3] = .2  # Recovers from the drawdown
        def picks(**kwargs):
            return rules.select(data,None,settings(**kwargs))[1].tolist()
        self.assertEqual(picks(sma=200),[1,3])
        self.assertEqual(picks(max_drawdown=10),[0,1,2,3])
        self.assertEqual(picks(max_drawdown=9),[0,1,3])
        self.assertEqual(picks(positive=True),[3])
        self.assertEqual(picks(positive=True,lookback=252),[0,1,3])

    def test_sizing_and_capacity(self):
        z = np.zeros((63, 3))
        z[0],z[1] = [.01,.02,.04],[-.01,-.02,-.04]
        def fit(**opts):
            return rules.allocate(z,settings(allocation="inverse_volatility",**opts))
        np.testing.assert_allclose(fit()[0],np.array([4,2,1])/7)
        np.testing.assert_allclose(fit(cap_pct=40,cash_pct=10)[0], [.4,1/3,1/6])
        np.testing.assert_allclose(fit(cap_pct=20,cash_pct=10)[0], [.2,.2,.2])
        np.testing.assert_array_equal(fit(cash_pct=100),np.zeros((2,3)))
        np.testing.assert_allclose(rules.allocate(z,settings(cash_pct=10))[0],[.3]*3)
        np.testing.assert_array_equal(rules.allocate(z*0,settings())[1],[0]*3)
        self.assertEqual(rules.allocate(z[:,:0],settings())[0].size,0)
        for method in ("inverse_volatility","risk_parity"):
            with self.assertRaisesRegex(ValueError,"positive volatility"):
                rules.allocate(z*0+.01,settings(allocation=method))

    def test_uncapped_risk_parity_against_dense_covariance(self):
        rng=np.random.default_rng(8201)
        for count in (1, 3, 20, 350):
            z=rng.normal(0,.005,(63,count)) + rng.normal(0,.01,(63,1))
            z[:,0] *= -3
            weights,risk = rules.allocate(z,settings(allocation="risk_parity",cash_pct=30))
            cov = np.atleast_2d(np.cov(z,rowvar=False))
            effects = weights * ((.8*cov + .2*np.diag(cov.diagonal())) @ weights)
            np.testing.assert_allclose(risk,effects/effects.sum(),atol=1e-12)
            np.testing.assert_allclose(risk,1/count,rtol=1e-9)
            self.assertAlmostEqual(weights.sum(),.7)

    def test_report_risk_after_cap_including_hedges(self):
        z=np.zeros((63,2))
        z[:2]=[[.01,-.04],[-.01,.04]]
        weights,risk=rules.allocate(z,settings(allocation="risk_parity",cap_pct=50))
        np.testing.assert_allclose(weights,[.5,.5])
        np.testing.assert_allclose(risk,np.array([1-3.2,16-3.2])/(17-6.4))
