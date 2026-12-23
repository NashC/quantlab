"""ETF signal tests using independently compounded total-return levels."""
from unittest import TestCase

import numpy as np

from quantlab.etf_signals import eligible


class SignalTests(TestCase):
    def test_against_compounded_prices(self):
        history = np.random.default_rng(271).normal(.0001, .017, (252, 100))
        before = history.copy()
        for n in (50, 100, 200, 252):
            levels = np.cumprod(1 + history[-n:], axis=0)
            trend = levels[-1] > levels.mean(axis=0)
            positive = levels[-1] > 1
            for rule, expected in (("none", np.ones(100, dtype=bool)), ("trend", trend),
                                   ("absolute", positive), ("both", trend & positive)):
                result = eligible(history, rule, n)
                self.assertEqual(result.dtype, bool)
                np.testing.assert_array_equal(result, expected)
        np.testing.assert_array_equal(history, before)

    def test_window_edges_signal_day_and_strict_ties(self):
        history = np.zeros((252, 5))
        history[-51] = .3
        history[-50] = [.1, -.2, 0., 0., 0.]
        history[-2, 4] = 1.
        history[-1] = [0., .1, .1, 0., -.5]
        np.testing.assert_array_equal(eligible(history, "trend", 50), [0,1,1,0,0])
        np.testing.assert_array_equal(eligible(history, "absolute", 50), [1,0,1,0,0])
        np.testing.assert_array_equal(eligible(history, "both", 50), [0,0,1,0,0])

    def test_empty_and_extreme_finite_returns(self):
        self.assertEqual(eligible(np.empty((252, 0)), "both", 252).shape, (0,))
        with np.errstate(all="raise"):
            history = np.tile([100., -.99], (252, 1))
            np.testing.assert_array_equal(eligible(history, "both", 252), [True,False])

    def test_bad_inputs_rejected_even_without_filter(self):
        history = np.zeros((252, 2))
        for rule, n in (("other", 50), (None, 50), ("none", 63), ("trend", 50.),
                        ("both", True)):
            with self.assertRaises(ValueError):
                eligible(history, rule, n)
        for bad in (history[1:], history[:, 0], history.astype("f"), np.ma.array(history),
                    history-1, history+np.nan, history+np.inf):
            with self.assertRaises(ValueError):
                eligible(bad, "none", 252)
