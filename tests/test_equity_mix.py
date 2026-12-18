"""P28 fixed mandates and independent checks against synthetic P27 controls."""

from decimal import Context, Decimal as D, Inexact, ROUND_UP, localcontext
import unittest
from unittest.mock import patch

from quantlab import equity_mix, multi_weights
from quantlab.codec import json_bytes
from quantlab.explore_multi import UNIVERSE


class EquityMixTests(unittest.TestCase):
    def test_all_levels_preserve_exposure_and_isolate_stock_mix(self):
        grid = equity_mix.targets()
        stocks = {"SPY", "IWM", "EFA", "EEM", "VNQ"}
        rest = {"AGG", "DBC", "GLD", "LQD", "TIP", "TLT"}
        self.assertEqual(len(grid), 12)
        for target in grid.values():
            self.assertEqual(set(target), stocks | rest | {"BIL"})
            self.assertEqual(sum(map(D, target.values())), 1)
            self.assertEqual(D(target["BIL"]), D(".2"))
        for p in range(40, 81, 10):
            single = grid[f"spy_{p}"]
            broad = grid[f"broad_{p}"]
            self.assertEqual(D(single["SPY"]), D(p) / 100)
            self.assertTrue(all(single[s] == "0" for s in stocks - {"SPY"}))
            self.assertTrue(all(D(broad[s]) == D(p) / 500 for s in stocks))
            self.assertTrue(all(single[s] == broad[s] for s in rest))
            amount = D(80 - p) / 100
            self.assertEqual(sum(D(broad[s]) for s in rest), amount)
            self.assertTrue(all(D(broad[s]) == round(amount / 6, 14) for s in rest - {"AGG"}))

    def test_exact_p27_reproduction_and_no_shared_mutable_control(self):
        names = sorted(set(UNIVERSE) - {"BIL"})
        # Synthetic distinct returns allow the P27 fitter to produce its control.
        columns = [[D(int(i % len(names) == j)) / 100 for i in range(252)] for j in range(len(names))]
        with localcontext(Context(prec=80)):
            weights, _ = multi_weights._fit(names, columns)
        grid = equity_mix.targets()
        self.assertEqual(grid["equal"], weights["equal"])
        control = dict(dict.fromkeys(UNIVERSE, "0"), SPY="0.8", BIL="0.2")
        self.assertEqual(grid["spy_80"], control)
        self.assertEqual(grid["passive"], control)
        grid["passive"]["SPY"] = "0"
        self.assertEqual(grid["spy_80"], control)
        self.assertEqual(equity_mix.targets()["passive"], control)

    def test_no_estimates_or_caller_rounding_affect_the_mandates(self):
        expected = json_bytes(equity_mix.targets())
        with patch.object(multi_weights, "decisions", side_effect=AssertionError), localcontext(prec=2) as ctx:
            ctx.rounding = ROUND_UP
            ctx.traps[Inexact] = True
            grid = equity_mix.targets()
            equity_mix.verify(grid)
            self.assertEqual(json_bytes(grid), expected)

    def test_redistributions_with_unchanged_totals_are_rejected(self):
        grid = equity_mix.targets()
        for key, a, b in [("spy_60", "SPY", "IWM"), ("broad_40", "EFA", "VNQ"),
                          ("equal", "AGG", "TIP"), ("passive", "BIL", "GLD"),
                          ("broad_70", "TLT", "LQD"), ("spy_50", "SPY", "AGG")]:
            target = grid[key]
            tick = D("1e-14")
            changes = {a: str(D(target[a]) - tick), b: format(D(target[b]) + tick, "f")}
            with self.subTest(key=key), patch.dict(target, changes), self.assertRaises(ValueError):
                equity_mix.verify(grid)
        # Relocating the residual still leaves the same sleeve totals and dispersion.
        target = grid["broad_40"]
        with patch.dict(target, AGG=target["DBC"], DBC=target["AGG"]), self.assertRaises(ValueError):
            equity_mix.verify(grid)

    def test_missing_or_unsafe_values(self):
        grid = equity_mix.targets()
        for value in (None, False, 0.2, D(".2"), "NaN", "-0.2", "Inf", "2e-1", "0." + "0"*40):
            with patch.dict(grid["equal"], BIL=value), self.assertRaises(ValueError):
                equity_mix.verify(grid)
        for bad in [None, {}, dict(grid, extra=grid["equal"]), dict(grid, passive={"SPY": "0.8", "BIL": "0.2"})]:
            with self.assertRaises(ValueError):
                equity_mix.verify(bad)
        grid.pop("spy_40")
        with self.assertRaises(ValueError):
            equity_mix.verify(grid)
