"""Hand-computed checks for per-ETF dollar and return attribution."""

import json
import unittest
from dataclasses import replace
from decimal import Decimal as D, ROUND_DOWN, localcontext

from quantlab.attribution import attribution, contributions
from quantlab.execution import execute


A = {"A": D(1), "B": D(0)}
B = {"A": D(0), "B": D(1)}
HALF = {"A": D(".5"), "B": D(".5")}


class AttributionTest(unittest.TestCase):
    def test_drift_returns_not_rebalanced_weights_and_active_identity(self):
        rows = (A, A, {"A": D("-.25"), "B": D(".2")})
        hold = execute(rows, {0: HALF}, starting_cash=D(100))
        reset = execute(rows, {0: HALF, 1: HALF}, starting_cash=D(100))
        # Hold ends at (150,60). Rebalance transfers 25 from A to B
        # after close one, ending at (112.50,90). Trades are never gains.
        report = attribution(rows, reset, hold)
        self.assertNotIn("periods", report)
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        a, b = report["assets"]["A"], report["assets"]["B"]
        self.assertEqual(a["benchmark"]["net"], 100)
        self.assertEqual(a["candidate"]["net"], 87.5)
        self.assertEqual(a["active"]["net"], -12.5)
        self.assertEqual(b["active"]["net"], 5)
        self.assertEqual(report["total"]["active"]["contribution"], -.075)
        self.assertEqual(report["total"]["active"]["traded"], 50)
        self.assertEqual(report["total"]["candidate"], contributions(rows, reset)["total"])

    def test_per_leg_spreads_commissions_and_slippage_entry_only(self):
        result = execute((), {0: HALF}, starting_cash=D("101.50"), commission_bps=D(20),
                         half_spread_bps={"B": D(150), "A": D(50)}, slippage_bps=D(30))
        report = contributions((), result, periods=True)
        a, b = report["assets"]["A"], report["assets"]["B"]
        self.assertEqual(a, dict(gross=0, traded=50, commission=.1, slippage=.15, spread=.25,
                                 fees=.5, net=-.5, contribution=-.5 / 101.5))
        self.assertEqual(b["spread"], .75)
        self.assertEqual(b["net"], -1)
        self.assertEqual(report["total"]["net"], -1.5)
        total = report["periods"][0]["total"].copy()
        self.assertEqual(total.pop("period_contribution"), total["contribution"])
        self.assertEqual(total, report["total"])

    def test_delayed_switch_final_charge_and_pending_order(self):
        rows = (A, A, B)
        delayed = execute(rows, {0: A, 1: B, 2: A, 3: B}, delay=1,
                          starting_cash=D(101), commission_bps=D(100))
        report = contributions(rows, delayed, periods=True)
        self.assertEqual([(p["scheduled"], p["start"], p["through"]) for p in report["periods"]],
                         [(0, 0, 2), (1, 2, 3), (2, 3, 3)])
        first, switch, last = report["periods"]
        self.assertEqual(first["assets"]["A"]["net"], 299)
        self.assertEqual(first["assets"]["B"]["traded"], 0)
        self.assertEqual(switch["assets"]["A"]["net"], -4)  # Selling 400 at 1%.
        bought = 396 / 1.01
        self.assertAlmostEqual(switch["assets"]["B"]["gross"], bought)
        self.assertAlmostEqual(switch["assets"]["B"]["fees"], .01 * bought)
        self.assertEqual(last["total"]["gross"], 0)
        self.assertLess(last["total"]["net"], 0)
        self.assertAlmostEqual(last["assets"]["B"]["fees"], 2 * bought * .01)
        for key, total in report["total"].items():
            self.assertAlmostEqual(sum(p["total"][key] for p in report["periods"]), total)
        self.assertAlmostEqual(report["total"]["contribution"], float(delayed.ending_wealth / 101 - 1))

    def test_benchmark_is_measured_across_candidate_boundaries(self):
        rows = (A, A, B)
        candidate = execute(rows, {0: A, 1: B}, delay=1, starting_cash=D(100))
        benchmark = execute(rows, {0: A, 1: B}, starting_cash=D(100))
        report = attribution(rows, candidate, benchmark, periods=True)
        early, late = report["periods"]
        self.assertEqual(early["total"]["active"]["net"], 200)
        self.assertEqual(early["total"]["benchmark"]["traded"], 500)
        self.assertEqual(late["total"]["benchmark"]["traded"], 0)
        self.assertEqual(late["total"]["active"]["net"], 200)
        self.assertEqual(report["total"]["active"]["contribution"], 4)

    def test_return_gap_and_dollar_gap_can_have_opposite_signs(self):
        # 200 earns 6%, 100 earns 10%. Candidate earns $2 more but lags by 4 pp.
        rows = (A, dict(A=D(".06"), B=D(".10")))
        left = execute(rows, {0: A, 1: A}, starting_cash=D(100))
        right = execute(rows, {0: B}, starting_cash=D(100))
        period = attribution(rows, left, right, periods=True)["periods"][1]
        self.assertEqual(period["total"]["active"]["contribution"], .02)
        self.assertEqual(period["total"]["active"]["period_contribution"], -.04)
        self.assertEqual(period["assets"]["A"]["active"]["period_contribution"], .06)
        self.assertEqual(period["assets"]["B"]["active"]["period_contribution"], -.10)

    def test_closed_round_trip_gains_exclude_capital_transfers(self):
        rows = (B, A)
        result = execute(rows, {0: A, 1: B, 2: A}, starting_cash=D(10))
        report = contributions(rows, result)
        for asset in report["assets"].values():
            self.assertEqual(asset["net"], 0)
        self.assertEqual(report["total"]["traded"], 50)

    def test_reject_unmatched_markets_and_inconsistent_ledger(self):
        candidate = execute((A,), {0: HALF})
        entry, end = candidate.ledger
        for other in (
            execute((A,), {0: HALF}, starting_cash=D(10)),
            execute((), {0: HALF}),
            execute(({"X": D(0)},), {0: {"X": D(1)}}),
            execute((B,), {0: HALF}),
            replace(candidate, fees=D(1)),
            replace(candidate, unfilled=(1,)),
            replace(candidate, ending_wealth=D("NaN")),
            replace(candidate, ledger=(entry, replace(end, index=2))),
            replace(candidate, ledger=(entry, replace(end, decision=2))),
            replace(candidate, ledger=(entry, replace(end, holdings={"A": D("NaN"), "B": D(0)}))),
            replace(candidate, ledger=(entry, replace(end, spread=D("0.01")))),
            replace(candidate, ledger=(entry, replace(end, trades={"A": D(1), "B": D(-1)}))),
        ):
            with self.subTest(other=other), self.assertRaises(ValueError):
                attribution((A,), candidate, other)
        for row in ({"A": D(1)}, {"A": D(1), "B": D("NaN")}, {"A": D(1), "B": D(-1)}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                contributions((row,), candidate)

    def test_precision_isolated_and_identical_paths_have_zero_active_values(self):
        rows = (A, B) * 8
        result = execute(rows, {0: HALF, 3: B}, commission_bps=D("1.23"))
        report = attribution(rows, result, result, periods=True)
        with localcontext(prec=3, rounding=ROUND_DOWN):
            self.assertEqual(report, attribution(rows, result, result, periods=True))
        self.assertFalse(any(report["total"]["active"].values()))
        self.assertNotIn("periods", contributions(rows, result))
