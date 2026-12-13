"""Numerical checks for paired, conditional walk-forward diagnostics."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D, localcontext
from math import prod
import unittest

import numpy as np

from quantlab.codec import json_bytes
from quantlab.execution import execute
from quantlab.walk_confidence import walk_confidence


A = dict(A=D(1), B=D(0))
B = dict(A=D(0), B=D(1))


class WalkConfidenceTests(unittest.TestCase):
    def setUp(self):
        self.dates = [date(2020, 1, 1) + timedelta(days=i) for i in range(42)]
        self.moves = [dict(A=D(".01") if i < 17 else D("-.003"), B=D(0)) for i in range(41)]
        self.options = dict(delay=2, commission_bps=D(100))
        self.base = self.run_path(B, B, B)
        self.switch = self.run_path(A, B, A)
        self.paths = dict(switch=self.switch, always=self.run_path(A, A, A))

    def run_path(self, entry, second, third):
        return execute(self.moves, {0: entry, 15: second, 30: third}, **self.options)

    def report(self):
        return walk_confidence(self.dates, self.base, self.paths, block=4, draws=999, seed=32)

    def test_actual_fills_and_net_returns_reconcile_to_wealth(self):
        report = self.report()
        self.assertEqual(report["sessions"], 41)
        row = report["trials"]["switch"]
        periods = row["periods"]
        self.assertEqual([(r["filled"], r["through"]) for r in periods], [(0, 17), (17, 32), (32, 41)])
        # Entire account switches assets, paying 1% of sale and purchase notional.
        expected = [1.01 ** 17 / 1.01, .99 / 1.01, .99 / 1.01 * .997 ** 9]
        for r, value, base in zip(periods, expected, [1 / 1.01, 1., 1.], strict=True):
            self.assertAlmostEqual(r["gain"], value - 1)
            self.assertAlmostEqual(r["benchmark_gain"], base - 1)
            self.assertAlmostEqual(r["excess"], value - base)
        self.assertEqual((row["wins"], row["ties"]), (1, 0))
        self.assertAlmostEqual(prod(1 + r["gain"] for r in periods),
                               float(self.switch.ending_wealth / self.switch.starting_cash))
        means = []
        for start, stop in [(0, 17), (17, 32), (32, 41)]:
            gaps = self.daily()[:, 1]
            means.append(np.delete(gaps, slice(start, stop)).mean())
        np.testing.assert_allclose(row["leave_one_out_range"], [min(means), max(means)])

    def daily(self):
        # Hand-built excesses. Entry fee applies to both paths, each later
        # switch to the first interval of the incoming holding period.
        always = [.01 / 1.01] + [.01] * 16 + [-.003] * 24
        switch = always[:17] + [.99 / 1.01 - 1] + [0.] * 14 + [.997 * .99 / 1.01 - 1] + [-.003] * 8
        return np.column_stack([always, switch])

    def test_paired_draws_against_direct_blocks_with_partial_tail(self):
        report = self.report()
        daily = self.daily()
        observed = daily.mean(axis=0)
        starts = np.random.default_rng(32).integers(41, size=(999, 11))
        index = ((starts[:, :, None] + np.arange(4)) % 41).reshape(999, -1)[:, :41]
        errors = daily[index].mean(axis=1) - observed
        radius = sorted(abs(errors).max(axis=1))[949]
        p = ((errors >= observed - 1e-14).sum(axis=0) + 1) / 1000
        first, second = p.argsort()
        p[first] = min(1., p[first] * 2)
        p[second] = max(p[first], p[second])
        for i, name in enumerate(["always", "switch"]):
            row = report["trials"][name]
            self.assertAlmostEqual(row["mean_daily_excess"], observed[i])
            np.testing.assert_allclose(row["simultaneous_ci"], observed[i] + np.array([-radius, radius]))
            self.assertAlmostEqual(row["p_holm"], p[i])

    def test_identical_no_inference_and_reproducible_report(self):
        self.paths["self"] = self.base
        expected = self.report()
        row = expected["trials"]["self"]
        self.assertEqual(expected["family_size"], 3)
        self.assertEqual(row["status"], "NO_VARIATION")
        self.assertEqual(row["ties"], 3)
        self.assertIsNone(row["simultaneous_ci"])
        self.assertIsNone(row["p_holm"])
        self.paths = dict(reversed(self.paths.items()))
        with localcontext(prec=6):
            self.assertEqual(json_bytes(expected), json_bytes(self.report()))

    def test_mismatch_fails_before_inference(self):
        changes = self.moves.copy()
        changes[2] = dict(A=D(".011"), B=D(0))
        for path in (
            execute(changes, {0: A, 15: B, 30: A}, **self.options),
            execute(self.moves, {0: A, 15: B, 31: A}, **self.options),
            execute(self.moves, {0: A, 15: B, 30: A}, delay=2),
            execute(self.moves, {0: A, 15: B, 30: A}, delay=1, commission_bps=D(100)),
            replace(self.switch, ledger=self.switch.ledger[:-1]),
            replace(self.switch, ending_wealth=D(0)),
            replace(self.switch, ledger=(replace(self.switch.ledger[0], fees=D("NaN")),
                                         *self.switch.ledger[1:])),
        ):
            self.paths["switch"] = path
            with self.assertRaises(ValueError):
                self.report()

    def test_block_sensitivity_keeps_fixed_daily_gaps_and_primary_inference(self):
        def run(block, extra=()):
            return walk_confidence(self.dates, self.base, self.paths, block=block, draws=999, seed=32,
                                   sensitivity_blocks=extra)
        expanded = run(4, (1, 3))
        for n in (1, 3):
            alternative = run(n)
            self.assertEqual(expanded["input_sha256"], alternative["input_sha256"])
            for name, row in expanded["trials"].items():
                for field, value in row["sensitivity"][str(n)].items():
                    self.assertEqual(value, alternative["trials"][name][field])
        for row in expanded["trials"].values():
            del row["sensitivity"]
        self.assertEqual(expanded, self.report())
        for invalid in ((4,), (1, 1), (10,), (True,)):
            with self.assertRaises(ValueError):
                run(4, invalid)

    def test_matching_forged_schedules_and_fee_components_are_rejected(self):
        for edit in (dict(decision=4), dict(commission=D(0)), dict(trades={"A": D(0), "B": D(0)})):
            marks = list(self.switch.ledger)
            marks[17] = replace(marks[17], **edit)
            path = replace(self.switch, ledger=tuple(marks))
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                walk_confidence(self.dates, path, dict(one=path, two=path), block=4)

    def test_invalid_windows_or_dates(self):
        for schedule in ({0: A}, {0: A, 39: B}, {0: A, 40: B}):
            path = execute(self.moves, schedule, **self.options)
            with self.assertRaises(ValueError):
                walk_confidence(self.dates, path, dict(first=path, second=path), block=4)
        with self.assertRaises(ValueError):
            walk_confidence(self.dates, self.base, self.paths)  # too short for 21-session blocks
        self.dates[1] = self.dates[0]
        with self.assertRaises(ValueError):
            self.report()
