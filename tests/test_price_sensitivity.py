"""Bound provider effects without choosing a portfolio or resolving the disputed data."""

import json
import random
import tempfile
import unittest
from datetime import date
from fractions import Fraction as F
from pathlib import Path
from unittest.mock import patch

from quantlab.history import capture
from quantlab.price_sensitivity import _bounds, main, sensitivity
from test_history_qualification import DAYS, END, paired


class PriceSensitivityTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def snapshot(self, name, price, symbols=("SPY", "IEF", "BIL")):
        folder = paired(self.home / name, symbols)
        for filename in ("adj.csv", "raw.csv"):
            file = folder / filename
            file.write_text(file.read_text().replace(
                f"{DAYS[1]},SPY,100,100,100,100,", f"{DAYS[1]},SPY,{price},{price},{price},{price},"))
        return capture(self.home, "Marilux", [folder], END)

    def check(self, left, right):
        return sensitivity(self.home, left, right, start=date.fromisoformat(DAYS[0]), through=END)

    def test_threshold_direction_and_tamper(self):
        right, _ = self.snapshot("a", "100")
        left, manifest = self.snapshot("b", "100.01")
        review = self.check(left, right)
        self.assertFalse(review["research_authorized"])
        self.assertEqual(review["comparison_status"], "REVIEW")  # raw close mismatch
        terminal = review["joint_bounds"]["terminal"]
        self.assertEqual(terminal["signed_gap_bp"], "1")
        self.assertEqual(terminal["symbol"], "SPY")
        self.assertFalse(terminal["over_one_bp"])
        self.assertEqual(self.check(right, left)["joint_bounds"]["terminal"]["signed_gap_bp"], "-1")
        higher, _ = self.snapshot("c", "100.01000000001")
        point = self.check(higher, right)["joint_bounds"]["terminal"]
        self.assertTrue(point["over_one_bp"])
        self.assertEqual(point["absolute_bound_bp"], "1.000001")
        (self.home / "history/objects" / manifest["normalized_sha256"]).write_text("changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check(left, right)

    def test_missing_fund_suppresses_joint_bound_and_returns_nonzero(self):
        full, _ = self.snapshot("full", "100")
        partial, _ = self.snapshot("partial", "101", ("SPY", "BIL"))
        with patch("sys.argv", ["sensitivity", "--home", str(self.home), "--candidate", partial,
                               "--reference", full, "--start", DAYS[0], "--through", DAYS[-1]]), \
                patch("builtins.print") as output, self.assertRaises(SystemExit) as exc:
            main()
        self.assertEqual(exc.exception.code, 2)
        report = json.loads(output.call_args.args[0])
        self.assertIsNone(report["joint_bounds"])
        self.assertEqual(report["unavailable_funds"], ["IEF"])
        self.assertIsNone(report["funds"]["IEF"]["bounds"])
        self.assertEqual(report["funds"]["SPY"]["bounds"]["terminal"]["signed_gap_bp"], "100")

    def test_reanchoring_cancels_and_interim_difference_survives_matching_endpoint(self):
        days = ("a", "b", "c")
        def prices(values):
            return dict(zip(days, map(F, values)))
        base = prices([10, 8, 10])
        same = _bounds(days, {"A": (prices([20, 16, 20]), base)})
        self.assertEqual(same["drawdown_bound_bp"], "0.000000")
        change = _bounds(days, {"A": (prices([20, 12, 20]), base)})
        self.assertEqual(change["terminal"]["signed_gap_bp"], "0")
        self.assertEqual(change["worst_close"]["signed_gap_bp"], "-2000")
        self.assertEqual(change["drawdown_bound_bp"], "2500.000000")

    def test_sub_threshold_opposing_errors_can_amplify_the_portfolio_gap(self):
        right, _ = self.snapshot("a", "100")
        folder = paired(self.home / "b", ("SPY", "IEF", "BIL"))
        adj = folder / "adj.csv"
        text = adj.read_text()
        for symbol, price, replacement in (("SPY", "100", "100.008"), ("BIL", "101", "100.992")):
            prefix = f"{DAYS[0]},{symbol},"
            text = text.replace(prefix + (price+",")*4, prefix + (replacement+",")*4)
        adj.write_text(text)
        left, _ = capture(self.home, "Marilux", [folder], END)
        result = self.check(left, right)
        self.assertEqual(result["comparison_status"], "AGREE")
        self.assertFalse(result["joint_bounds"]["worst_close"]["over_one_bp"])
        gap = result["joint_bounds"]["return_gap"]["terminal"]
        self.assertEqual((gap["low_symbol"], gap["high_symbol"]), ("SPY", "BIL"))
        self.assertGreater(F(gap["absolute_bound_bp"]), F("1.59"))
        self.assertIn("return_gap", result["joint_bounds_over_one_bp"])
        with patch("sys.argv", ["sensitivity", "--home", str(self.home), "--candidate", left,
                                "--reference", right, "--start", DAYS[0], "--through", DAYS[-1]]), \
                patch("builtins.print"), self.assertRaises(SystemExit) as exc:
            main()
        self.assertEqual(exc.exception.code, 2)

    def test_common_shift_does_not_move_relative_returns(self):
        days = range(3)
        a, b = list(map(F, [10, 11, 12])), list(map(F, [10, 10, 10]))
        limits = _bounds(days, {"A": (a, b), "B": (a, b)})
        self.assertEqual(limits["return_gap"]["worst_close"]["absolute_bound_bp"], "0.000000")
        self.assertTrue(limits["terminal"]["over_one_bp"])

    def test_independent_direct_replay_with_drift_and_distinct_peaks(self):
        rng = random.Random(458)
        days = range(18)
        def draw():
            return [F(rng.randrange(50, 130)) for _ in days]
        for _ in range(40):
            paths = {s: (draw(), draw()) for s in ("A", "B", "C")}
            bounds = _bounds(days, paths)
            baseline = None
            for weights in ((1, 0, 0), (0, 2, 3), (6, 2, 2)):
                def replay(side):
                    units = [F(w, sum(weights))/p[side][0] for w, p in zip(weights, paths.values())]
                    wealth = [sum(u*p[side][i] for u, p in zip(units, paths.values())) for i in days]
                    loss = max(1-x/max(wealth[:i+1]) for i, x in enumerate(wealth))
                    return wealth, loss
                a, la = replay(0)
                b, lb = replay(1)
                changes = [x-y for x,y in zip(a,b)]
                if baseline is None:
                    baseline = changes
                gap = [abs(x-y)*10000 for x,y in zip(changes, baseline)]
                limits = bounds["return_gap"]
                self.assertLessEqual(gap[-1], F(limits["terminal"]["absolute_bound_bp"]))
                self.assertLessEqual(max(gap), F(limits["worst_close"]["absolute_bound_bp"]))
                self.assertLessEqual(abs(la-lb)*10000, F(bounds["drawdown_bound_bp"]))
                self.assertLessEqual(abs(a[-1]-b[-1])*10000, F(bounds["terminal"]["absolute_bound_bp"]))
                self.assertLessEqual(max(abs(x-y) for x, y in zip(a, b))*10000,
                                     F(bounds["worst_close"]["absolute_bound_bp"]))
