"""Check replacement, capacity and timing for ranked equal slots."""
from unittest import TestCase

import numpy as np

from quantlab.etf_replace import select


class ReplacementTests(TestCase):
    def setUp(self):
        self.r = np.random.default_rng(39).normal(0, .01, (252, 6))
        self.labels = [dict(asset=a, flagged=i in (0, 2, 4))
                       for i, a in enumerate(["A", "A", "B", "Unknown", "C", "D"])]
        self.c = dict(asset_cap=100, flagged_cap=100, correlation=0)

    def pick(self, n, **kwargs):
        return select(self.r, self.labels, n, dict(self.c, **kwargs))

    def test_unchanged_ranking_and_whole_slots(self):
        np.testing.assert_array_equal(self.pick(2), [.5,.5,0,0,0,0])
        np.testing.assert_array_equal(self.pick(2, asset_cap=50, flagged_cap=50), [.5,0,0,.5,0,0])
        np.testing.assert_array_equal(self.pick(2, flagged_cap=49), [0,.5,0,.5,0,0])
        np.testing.assert_array_equal(self.pick(3, asset_cap=33), np.zeros(6))

    def test_unknown_and_unfilled_cash(self):
        self.labels[5]["asset"] = "Unknown"
        np.testing.assert_array_equal(self.pick(4, asset_cap=25, flagged_cap=0), [0,.25,0,.25,0,0])
        np.testing.assert_array_equal(self.pick(8), np.full(6, .125))
        self.assertEqual(select(self.r[:, :0], [], 4, self.c).size, 0)

    def test_correlation_skip_flat_and_allow_opposite(self):
        self.r[-63:,1] = self.r[-63:,0]
        self.r[-63:,2] = .01
        self.r[-63:,3] = -self.r[-63:,0]
        before = self.r.copy()
        np.testing.assert_array_equal(self.pick(2, correlation=90), [.5,0,0,.5,0,0])
        np.testing.assert_array_equal(self.r, before)

    def test_rejected_candidates_never_block(self):
        self.r[:,1] = self.r[:,0]
        self.r[:,2] = self.r[:,3]
        np.testing.assert_array_equal(self.pick(2, correlation=90, flagged_cap=0), [0,.5,0,.5,0,0])

    def test_invalid_inputs(self):
        for n in (False, 0, -1, 2.5):
            with self.assertRaises(ValueError):
                self.pick(n)
        with self.assertRaises(ValueError):
            self.pick(2, correlation=100)
        with self.assertRaises(ValueError):
            select(self.r[:-1], self.labels, 2, self.c)
        with self.assertRaises(ValueError):
            select(self.r, self.labels[:-1], 2, self.c)
