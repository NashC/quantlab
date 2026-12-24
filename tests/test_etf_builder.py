"""Portfolio arithmetic and signal boundaries for ETF builder rules."""
from unittest import TestCase

import numpy as np

from quantlab.etf_builder import run


class BuilderTests(TestCase):
    def setUp(self):
        self.rules = dict(entry="none", period=50, exit_drawdown=0, volatility_target=0)
        self.history = np.zeros((252, 3))
        self.target = np.array([.25, 0., .5])
        self.picked = np.array([2, 0])

    def apply(self, **rules):
        def simulate(settings, adjust):
            return dict(weights=adjust(self.history, self.target, self.picked, "signal", "fill"))
        return run(dict(builder=dict(self.rules, **rules), settings={}), simulate)

    def test_disabled_preserves_existing_sizing(self):
        result = self.apply()
        np.testing.assert_array_equal(result["weights"], self.target)
        self.assertEqual(result["builder"], dict(mean_cash=.25, filtered=0, scaled=0))

    def test_current_drawdown_threshold_and_window(self):
        self.history[-63, 2] = -.1
        self.history[-64, 0] = -.25
        self.history[-2:, 0] = [-.2, .25]
        result = self.apply(exit_drawdown=10)
        np.testing.assert_array_equal(result["weights"], [.25,0,0])
        self.assertEqual(result["builder"]["filtered"], 1)
        self.assertEqual(self.target[2], .5)

    def test_scale_after_filter_with_idle_cash(self):
        self.history[-1] = [.4, .9, -.6]
        # Only the first ETF passes. One 10% portfolio gain over 63 returns
        # gives 20% annual sample volatility, so a 10% limit halves the sleeve.
        result = self.apply(entry="both", exit_drawdown=10, volatility_target=10)
        np.testing.assert_allclose(result["weights"], [.125,0,0])
        self.assertEqual(result["builder"], dict(filtered=1, scaled=1, mean_cash=.875))

    def test_no_leverage_or_empty_selection(self):
        np.testing.assert_array_equal(self.apply(volatility_target=5)["weights"], self.target)
        self.picked = np.array([], dtype=int)
        self.target[:] = 0.
        self.assertEqual(self.apply(exit_drawdown=5, volatility_target=10)["builder"],
                         dict(mean_cash=1., filtered=0, scaled=0))

    def test_summary_includes_every_fill(self):
        def simulate(settings, adjust):
            for last in (.4, -.2):
                self.history[-1, 0] = last
                adjust(self.history, self.target, self.picked, "signal", "fill")
            return {}
        rules = dict(self.rules, entry="absolute", volatility_target=10)
        result = run(dict(settings={}, builder=rules), simulate)
        self.assertEqual(result["builder"], dict(filtered=3, scaled=1, mean_cash=.9375))

    def limited(self, asset=100, flagged=100, corr=0, top=2, **rules):
        packet = dict(instruments=[dict(code="C",asset_class="Equity",direction="inverse"),
                                   dict(code="B"),dict(code="A",asset_class="Equity")])
        limits = dict(asset_cap=asset, flagged_cap=flagged, correlation=corr)
        plan = dict(settings=dict(top_n=top,lookback=63,ranking="momentum"),
                    symbols=["A","B","C"],builder=dict(self.rules,limits=limits,**rules))
        def simulate(settings, adjust):
            return dict(weights=adjust(self.history, self.target, self.picked, "signal", "fill"))
        return run(plan, simulate, packet)

    def test_caps_apply_to_survivors_before_volatility(self):
        self.history[-1] = [.4, 0., -.2]
        result = self.limited(asset=10,entry="absolute",volatility_target=10)
        # The remaining 10% position has annual volatility 8%, so no further cut.
        np.testing.assert_allclose(result["weights"], [.1,0,0])
        self.assertEqual(result["builder"],dict(filtered=1,constrained=1,scaled=0,mean_cash=.9))
        np.testing.assert_allclose(self.limited(flagged=10)["weights"], [.25,0,.1])
        np.testing.assert_allclose(self.limited(asset=30, top=0)["weights"], [.1,0,.2])
        self.assertEqual(self.limited()["builder"]["constrained"],0)

    def test_correlation_prefers_higher_rank_even_when_all_fit(self):
        self.history[-1] = [.4, 0., .2]
        np.testing.assert_allclose(self.limited(corr=90)["weights"], [.25,0,0])
        self.history[-1] = [.1, 0., .2]
        np.testing.assert_allclose(self.limited(corr=90)["weights"], [0,0,.5])
        np.testing.assert_allclose(self.limited(corr=90,flagged=0)["weights"], [.25,0,0])
        with self.assertRaises(ValueError):
            self.limited(corr=90,top=0)
        with self.assertRaises(ValueError):
            self.limited(corr=100)
        with self.assertRaises(ValueError):
            self.apply(limits=None)

    def test_reject_invalid_and_mixed_controls(self):
        for invalid in (dict(period=63), dict(period=50.), dict(entry="all"), dict(exit_drawdown=91),
                        dict(volatility_target=True), dict(volatility_target=101), dict(extra=True)):
            with self.assertRaises(ValueError):
                self.apply(**invalid)
        for mode in ("trial", "risk", "portfolio"):
            with self.assertRaises(ValueError):
                run(dict(settings={}, builder=self.rules, **{mode:None}), None)
