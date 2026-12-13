"""Independent checks of entry, close timing and trading friction on invented paths."""

import unittest
from decimal import Decimal as D, ROUND_DOWN, localcontext

from quantlab.execution import execute, holding_periods


HALF = {"A": D(".5"), "B": D(".5")}
A = {"A": D(1), "B": D(0)}
B = {"A": D(0), "B": D(1)}
FLAT = {"A": D(0), "B": D(0)}


class ExecutionTest(unittest.TestCase):
    def test_charge_absolute_notional_per_asset_including_entry(self):
        result = execute(
            (A,), {0: HALF, 1: HALF}, starting_cash=D("101.50"),
            commission_bps=D(20), half_spread_bps={"B": D(150), "A": D(50)}, slippage_bps=D(30),
        )
        entry, rebalance = result.ledger
        self.assertEqual(entry.trades, {"A": D(50), "B": D(50)})
        self.assertEqual(entry.fees, D("1.50"))
        self.assertEqual(entry.commission, D(".20"))
        self.assertEqual(entry.spread, 1)
        self.assertEqual(entry.slippage, D(".30"))
        self.assertEqual(rebalance.marked, {"A": D(100), "B": D(50)})
        # Net proceeds from selling A at 99% fund the new B purchases at 102%.
        with localcontext(prec=65):
            x = D(150) / D("1.005")
            sold, bought = 100 - x / 2, x / 2 - 50
            tol = D("1e-45")
            self.assertAlmostEqual(rebalance.trades["A"], -sold, delta=tol)
            self.assertAlmostEqual(rebalance.trades["B"], bought, delta=tol)
            self.assertAlmostEqual(rebalance.spread, sold * D(".005") + bought * D(".015"), delta=tol)
            self.assertAlmostEqual(result.ending_wealth, x, delta=tol)
            self.assertAlmostEqual(result.max_drawdown, D(100) / D("101.5") - 1, delta=tol)
            self.assertEqual(rebalance.drawdown, 0)
            self.assertAlmostEqual(result.traded, 150, delta=tol)
            self.assertAlmostEqual(result.turnover, D(100) / D("101.5") + D(50) / 150, delta=tol)
            self.assertAlmostEqual(result.fees, result.commission + result.spread + result.slippage, delta=tol)

    def test_previous_positions_earn_through_fill_close_and_pending_decisions_queue(self):
        # The first switch fills after A doubled twice. The second fills after B doubled.
        rows = (A, A, B, {"A": D("-.25"), "B": D("-.5")})
        targets = {4: A, 3: B, 2: A, 1: B, 0: A}
        result = execute(rows, targets, delay=1, starting_cash=D(100))
        self.assertEqual([m.decision for m in result.ledger], [0, None, 1, 2, 3])
        self.assertEqual([m.wealth for m in result.ledger], [100, 200, 400, 800, 600])
        self.assertEqual(result.max_drawdown, D("-.25"))
        self.assertEqual(result.turnover, 7)  # entry and three complete switches
        self.assertEqual(result.unfilled, (4,))
        immediate = execute(rows, targets, starting_cash=D(100))
        self.assertEqual([m.wealth for m in immediate.ledger], [100, 200, 200, 200, 100])
        self.assertEqual(immediate.unfilled, ())

    def test_fill_to_fill_attribution_including_last_close_trade(self):
        # A doubles twice while the switch to B waits. The last fill still pays to switch back.
        with localcontext(prec=50):
            result = execute((A, A, B), {0: A, 1: B, 2: A, 3: B}, delay=1,
                             starting_cash=D(101), commission_bps=D(100))
            first, second, third = holding_periods(result)
            self.assertEqual([(p.scheduled, p.filled, p.through) for p in (first, second, third)],
                             [(0, 0, 2), (1, 2, 3), (2, 3, 3)])
            self.assertEqual(first.fees, 1)
            self.assertEqual(first.net_return, D(400) / 101 - 1)
            # Selling all and buying again retains 99/101 of starting wealth.
            self.assertAlmostEqual(second.net_return, D(198) / 101 - 1, places=46)
            self.assertAlmostEqual(third.net_return, D(99) / 101 - 1, places=46)
            self.assertEqual(result.unfilled, (3,))

    def test_outstanding_orders_have_no_cost_or_effect_until_they_fill(self):
        options = dict(delay=2, commission_bps=D(25), slippage_bps=D(50))
        short = execute((B, A), {0: A, 1: B, 2: HALF}, **options)
        self.assertEqual(short.unfilled, (1, 2))
        self.assertEqual(short.fees, short.ledger[0].fees)
        self.assertEqual(short.ledger, execute((B, A), {0: A}, **options).ledger)
        long = execute((B, A, B, A), {0: A, 1: B, 2: HALF}, **options)
        self.assertEqual(long.ledger[:3], short.ledger)
        self.assertEqual(long.unfilled, ())
        self.assertGreater(long.ledger[-1].fees, 0)

    def test_variable_costs_and_trade_sign_reversal_against_bisection(self):
        target = {"A": D(".5"), "B": D(".3"), "C": D(".2")}
        rates = {"A": D(".01"), "B": D(".02"), "C": D(".03")}
        result = execute(
            ({"A": D(".3"), "B": D("-.001"), "C": D("-.75")},), {0: target, 1: target},
            starting_cash=D("101.70"), half_spread_bps={s: v * 10000 for s, v in rates.items()},
        )
        fill = result.ledger[-1]
        self.assertEqual(fill.marked, {"A": D(65), "B": D("29.97"), "C": D(5)})
        self.assertGreater(sum(fill.marked.values()) * target["B"], fill.marked["B"])
        self.assertLess(fill.trades["B"], 0)
        with localcontext(prec=65):
            pretrade = sum(fill.marked.values())
            low, high = D(0), pretrade
            for _ in range(190):
                mid = (low + high) / 2
                fees = sum(rates[s] * abs(mid * target[s] - fill.marked[s]) for s in rates)
                if mid + fees > pretrade:
                    high = mid
                else:
                    low = mid
            self.assertAlmostEqual(result.ending_wealth, low, delta=D("1e-45"))
            self.assertAlmostEqual(fill.fees, fees, delta=D("1e-45"))
            self.assertAlmostEqual(sum(fill.trades.values()) + fill.fees, 0, delta=D("1e-45"))

    def test_identical_returns_avoid_phantom_trades_and_external_rounding(self):
        weights = {"A": D(".2317"), "B": D(".7683")}
        repeated = (dict.fromkeys(weights, D(".03134")),) * 10
        expected = execute(repeated, {0: weights, 10: weights}, commission_bps=D(5))
        self.assertEqual(expected.ledger[-1].traded, 0)
        self.assertEqual(expected.fees, expected.ledger[0].fees)
        with localcontext(prec=5, rounding=ROUND_DOWN):
            reverse = dict(reversed(weights.items()))
            self.assertEqual(execute(repeated, {0: reverse, 10: reverse}, commission_bps=D(5)), expected)

    def test_missing_invalid_and_unfillable_inputs_fail_closed(self):
        for targets in ({}, {1: A}, {False: A}, {0: A, 2: B}, {0: A, -1: B},
                        {0: A, 1: {"X": D(1)}}, {0: A, 1: FLAT}, {0: {"A": 1.0}}):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                execute((A,), targets, delay=3)
        for row in (None, {"A": D(0)}, {"A": D(0), "B": D(0), "C": D(0)},
                    *({"A": D(0), "B": r} for r in (D(-1), D("-1.1"), D("NaN"), D("Infinity"), .01))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                execute((row,), {0: A})
        for options in (dict(delay=True), dict(delay=-1), dict(delay=1.0), dict(starting_cash=D(0)),
                        dict(starting_cash=D("NaN")), dict(commission_bps=D(-1)), dict(slippage_bps=1.2),
                        dict(half_spread_bps={"A": D(0)}), dict(half_spread_bps={"A": D(0), "B": D("NaN")}),
                        dict(commission_bps=D(9998), slippage_bps=D(1), half_spread_bps=B)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                execute((A,), {0: A}, **options)
