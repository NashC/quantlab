"""Chronology, execution handoff and matched risk parity sensitivity checks."""

import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D, localcontext
from itertools import pairwise, product
from statistics import stdev

from quantlab.allocation import construct_allocations
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.execution import execute
from quantlab.walk_forward import walk_forward


SYMBOLS = ("SPY", "IEF", "BIL")


class WalkForwardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic_dataset()
        cls.plan = walk_forward(cls.data)
        cls.days = [b.session for b in cls.data.bars if b.symbol == "SPY"]
        cls.prices = {(b.symbol, b.session): b.adjusted_close for b in cls.data.bars}

    def subset(self, *, sessions=32, change=lambda bar: bar):
        bars = tuple(change(b) for b in self.data.bars
                     if b.session < self.days[sessions] and b.symbol in SYMBOLS)
        sha = digest(json_bytes(bars))
        return replace(self.data, bars=bars,
                       manifest=replace(self.data.manifest, normalized_sha256=sha, snapshot_sha256=sha))

    def test_chronology_and_single_window_equivalence(self):
        plan = self.plan
        self.assertEqual(plan.snapshot_sha256, self.data.manifest.snapshot_sha256)
        self.assertEqual((plan.lookback, plan.hold, plan.cap, plan.shrinkage), (252, 63, D(".6"), D(".5")))
        self.assertEqual(plan.sessions, tuple(self.days[253:]))
        self.assertEqual(len(plan.returns), 499)
        self.assertEqual([f.stop - f.start for f in plan.folds], [63] * 7 + [58])
        self.assertEqual([i for f in plan.folds for i in range(f.start, f.stop)], list(range(499)))
        for f in plan.folds:
            self.assertEqual(f.first_session, self.days[f.start])
            self.assertEqual(f.decision, self.days[f.start + 252])
            self.assertEqual((f.entry, f.through), (plan.sessions[f.start], plan.sessions[f.stop]))
            report = construct_allocations(
                self.data, SYMBOLS, first_session=f.first_session, last_session=f.decision,
                bounds=dict.fromkeys(SYMBOLS, (D(0), D(".6"))), shrinkage=D(".5"),
            )
            self.assertEqual(report.observations, 252)
            self.assertEqual(plan.targets[f.start], report.risk_parity.weights)
            self.assertEqual(plan.minimum_targets[f.start], report.minimum_variance.weights)
            self.assertEqual(plan.equal_targets[f.start], report.equal_weight.weights)

    def test_continuous_ledger_matches_fold_price_relatives(self):
        # Each old basket earns the entire move from its own fill to the next fill,
        # including the interval between the next decision and that fill.
        for targets in (self.plan.targets, self.plan.minimum_targets, self.plan.equal_targets):
            ledger = execute(self.plan.returns, targets, starting_cash=D(1)).ledger
            wealth = D(1)
            for f in self.plan.folds:
                wealth *= sum(targets[f.start][s] * self.prices[s, f.through] / self.prices[s, f.entry]
                              for s in SYMBOLS)
                self.assertAlmostEqual(ledger[f.stop].wealth, wealth, places=23)

    def test_fill_price_shock_only_influences_later_fits(self):
        def shock(b):
            if b.symbol == "SPY" and b.session == self.days[16]:
                return replace(b, adjusted_close=b.adjusted_close * 2)
            return b

        settings = dict(lookbacks=(6, 10), hold=5)
        orig = walk_forward(self.subset(), **settings)
        changed = walk_forward(self.subset(change=shock), **settings)
        self.assertEqual(orig.folds[1].entry, self.days[16])
        self.assertEqual(orig.folds[:2], changed.folds[:2])
        for before, after in zip(orig.stability, changed.stability, strict=True):
            self.assertEqual(before.weights[:2], after.weights[:2])
        for before, after in zip(orig.minimum_stability, changed.minimum_stability, strict=True):
            self.assertEqual(before.weights[:2], after.weights[:2])
        self.assertNotEqual(orig.returns[4], changed.returns[4])
        self.assertNotEqual(orig.folds[2].weights, changed.folds[2].weights)

    def test_stability_matches_one_way_transfers_and_per_asset_extrema(self):
        def purchases(old, new):
            return sum(max(D(0), new[s] - old[s]) for s in SYMBOLS)

        grid = {(r.lookback, r.cap, r.shrinkage): r for r in self.plan.stability}
        self.assertEqual(set(grid), set(product((126, 252), (D(".4"), D(".6"), D(1)), (D(0), D(".5"), D(1)))))
        self.assertEqual(grid[252, D(".6"), D(".5")].max_distance, 0)
        self.assertGreater(grid[126, D(".6"), D(".5")].mean_distance, 0)
        for row in grid.values():
            for weights in row.weights:
                self.assertEqual(sum(weights.values()), 1)
                self.assertTrue(all(0 < weight <= row.cap for weight in weights.values()))
            gaps = tuple(purchases(f.weights, w) for f, w in zip(self.plan.folds, row.weights, strict=True))
            turnover = sum(purchases(a, b) for a, b in pairwise(row.weights))
            self.assertEqual(row.distances, gaps)
            self.assertEqual(row.mean_distance, sum(gaps) / 8)
            self.assertEqual(row.max_distance, max(gaps))
            self.assertAlmostEqual(row.mean_turnover, turnover / 7, places=26)
            self.assertEqual(row.latest, row.weights[-1])
            for s in SYMBOLS:
                values = [w[s] for w in row.weights]
                self.assertEqual((row.low[s], row.high[s]), (min(values), max(values)))

    def test_uncapped_diagonal_matches_independent_inverse_volatility(self):
        for row in self.plan.stability:
            if row.cap != 1 or row.shrinkage != 1:
                continue
            for f, w in zip(self.plan.folds, row.weights, strict=True):
                end = self.days.index(f.decision)
                dates = self.days[end - row.lookback:end + 1]
                inverse = {}
                for s in SYMBOLS:
                    levels = [self.prices[s, d] for d in dates]
                    inverse[s] = 1 / stdev(float(b / a - 1) for a, b in pairwise(levels))
                for s in SYMBOLS:
                    self.assertAlmostEqual(float(w[s]), inverse[s] / sum(inverse.values()), places=9)

    def test_minimum_variance_stability_uses_its_own_baseline_and_inverse_variances(self):
        rows = self.plan.minimum_stability
        self.assertEqual(len(rows), 18)
        for row in rows:
            for fold, w, gap in zip(self.plan.folds, row.weights, row.distances, strict=True):
                self.assertEqual(sum(w.values()), 1)
                self.assertTrue(all(0 <= x <= row.cap for x in w.values()))
                self.assertEqual(gap, sum(max(D(0), w[s]-fold.minimum_variance[s]) for s in SYMBOLS))
                if (row.lookback, row.cap, row.shrinkage) == (252, D(".6"), D(".5")):
                    self.assertEqual(w, fold.minimum_variance)
                if row.cap == row.shrinkage == 1:
                    end = self.days.index(fold.decision)
                    dates = self.days[end-row.lookback:end+1]
                    levels = {s: [self.prices[s, d] for d in dates] for s in SYMBOLS}
                    inverse = {s: 1 / stdev(float(b/a-1) for a, b in pairwise(levels[s]))**2 for s in SYMBOLS}
                    for s in SYMBOLS:
                        self.assertAlmostEqual(float(w[s]), inverse[s]/sum(inverse.values()), places=9)

    def test_rejects_future_or_ambiguous_training_availability(self):
        for field in ("retrieved_at_utc", "first_seen_at_utc", "published_at_utc"):
            def late(b):
                if b.symbol == "BIL" and b.session == self.days[10]:
                    return replace(b, **{field: b.close_utc + timedelta(seconds=1)})
                return b

            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unavailable"):
                walk_forward(self.subset(change=late), lookbacks=(10,), hold=5)

    def test_rejects_unverified_bars_market_data_and_unusable_settings(self):
        small = self.subset()
        for invalid in (replace(small, bars=small.bars[1:]),
                        replace(small, manifest=replace(small.manifest, data_kind=DataKind.MARKET))):
            with self.assertRaises(ValueError):
                walk_forward(invalid, lookbacks=(10,), hold=5)
        for windows in ((3,), (), (True,), (10, 10), (4.5,), (25,)):
            with self.assertRaises(ValueError):
                walk_forward(small, lookbacks=windows, hold=5)
        for hold in (0, 1.0, True, -1):
            with self.assertRaises(ValueError):
                walk_forward(small, lookbacks=(6,), hold=hold)

    def test_decimal_context_and_window_order_do_not_change_results(self):
        panel = self.subset()
        expected = walk_forward(panel, lookbacks=(6, 10), hold=5)
        with localcontext(prec=6):
            self.assertEqual(walk_forward(panel, lookbacks=(10, 6), hold=5), expected)
