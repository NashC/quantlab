"""Audit synthetic refits, pairing, fill timing and spread calculations."""

import unittest
from decimal import Context, Decimal, localcontext
from unittest.mock import patch

import numpy as np

from quantlab.codec import json_bytes
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.dashboard.stress import CASH, COSTS, PASSIVE
from quantlab.execution import execute
from quantlab.walk_confidence import walk_confidence
from quantlab.walk_forward import walk_forward
from quantlab.walk_refit import _changes, _compare, _indices, _refit, _simulate, refit_study


class RefitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic_dataset()
        cls.plan = walk_forward(cls.data)
        with localcontext(Context(prec=50)):
            cls.changes = _changes(cls.data)

    def test_wrap_tail_and_joint_etf_moves(self):
        indices = _indices(np.array([6, 1, 4]), 3, 7)
        self.assertEqual(indices.tolist(), [6, 0, 1, 1, 2, 3, 4])
        np.testing.assert_array_equal(self.changes[indices][1], self.changes[0])

    def test_identity_matches_entire_walk_and_fill_day_is_excluded(self):
        with localcontext(Context(prec=50)):
            schedules, scored = _refit(self.data, self.plan, self.changes)
            self.assertEqual(schedules, dict(parity=self.plan.targets, minimum=self.plan.minimum_targets))
            self.assertEqual(scored, self.plan.returns)
            altered = self.changes.copy()
            altered[252 + 63, 1] = Decimal(".2")
            revised, scored = _refit(self.data, self.plan, altered)
            self.assertEqual(scored[62]["IEF"], Decimal(".2"))
            for key in schedules:
                for i in (0, 63):
                    self.assertEqual(revised[key][i], schedules[key][i])
                self.assertNotEqual(revised[key][126], schedules[key][126])

    def test_paired_differences_are_taken_before_quantiles(self):
        rows = [dict(a=(x, x, z), b=(y, y, -0.2))
                for x, y, z in ((4, 3, -0.1), (0, 2, -0.1), (2, 0, -0.2))]
        summary = _compare(rows, "a", "b")
        self.assertEqual(summary["positive_net_gaps"], 2)
        self.assertEqual(summary["smaller_losses"], 2)
        self.assertEqual(summary["higher_return_and_smaller_loss"], 1)
        self.assertAlmostEqual(summary["drawdown_cushion"]["median"], .1)
        self.assertEqual(summary["net_return_gap"]["median"], 1)
        self.assertAlmostEqual(summary["mean_daily_excess"]["p05"], -1.7)

    def test_seeded_refit_and_matching_conditional_observation(self):
        opts = dict(draws=20, block=42, seed=7, delay=2, cost="wide")
        with patch("quantlab.walk_refit._refit", wraps=_refit) as fits:
            report = refit_study(**opts)
        self.assertEqual(fits.call_count, opts["draws"])
        self.assertFalse(report["research_authorized"])
        self.assertEqual((report["source_returns"], report["scored_returns"], report["decisions"]),
                         (752, 499, 8))
        with localcontext(Context(prec=9)):
            self.assertEqual(json_bytes(report), json_bytes(refit_study(**opts)))

        def path(targets):
            return execute(self.plan.returns, targets, delay=2, starting_cash=CASH, **COSTS["wide"])

        benchmark = path(dict.fromkeys(self.plan.targets, PASSIVE))
        variants = dict(minimum=path(self.plan.minimum_targets), parity=path(self.plan.targets))
        p7 = walk_confidence(self.plan.sessions, benchmark, variants, draws=999)
        for name, trial in report["trials"].items():
            self.assertGreater(trial["mean_target_distance"]["median"], 0)
            self.assertLess(trial["mean_target_distance"]["median"], 1)
            self.assertGreater(trial["refit_minus_frozen"]["net_return_gap"]["p95"],
                               trial["refit_minus_frozen"]["net_return_gap"]["p05"])
            observed = trial["benchmarks"]["passive"]
            self.assertAlmostEqual(observed["observed_mean_daily_excess"],
                                   p7["trials"][name]["mean_daily_excess"], places=16)
            self.assertAlmostEqual(observed["observed_net_return_gap"],
                                   float((variants[name].ending_wealth - benchmark.ending_wealth) / CASH))

    def test_joint_grid_is_identical_to_standalone_and_reuses_fits(self):
        opts = dict(draws=20, block=21, seed=54)
        with patch("quantlab.walk_refit._refit", wraps=_refit) as fits:
            grid = _simulate(self.data, self.plan, [("wide", 2), ("free", 0)], **opts)
        self.assertEqual(fits.call_count, opts["draws"])
        self.assertEqual(grid["wide/2"]["starts_sha256"], grid["free/0"]["starts_sha256"])
        self.assertEqual(json_bytes(grid["wide/2"]), json_bytes(refit_study(cost="wide", delay=2, **opts)))

    def test_invalid_configuration(self):
        for opts in (dict(draws=0), dict(draws=True), dict(block=64), dict(block=0), dict(seed=-1),
                     dict(delay=False), dict(delay=1), dict(cost="unknown")):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                refit_study(**opts)
