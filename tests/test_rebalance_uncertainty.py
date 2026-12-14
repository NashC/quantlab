"""Exhaustive synthetic comparison with independent post-fee accounting."""

import unittest
from fractions import Fraction as F
from itertools import product
from statistics import stdev

from quantlab.portfolio import Rebalance
from quantlab.rebalance_uncertainty import _bounds, _monthly_overlap


def _trade(marked, weights, fee):
    # Enumerate signed trade directions instead of iterating target balances.
    gross = sum(marked)
    for signs in product((-1, 1), repeat=len(weights)):
        net = (gross + fee * sum(s * x for s, x in zip(signs, marked))) / (
            1 + fee * sum(s * w for s, w in zip(signs, weights)))
        balances = [net * w for w in weights]
        traded = sum(abs(x - y) for x, y in zip(balances, marked))
        if net + fee * traded == gross:
            return balances, traded / gross
    raise AssertionError("No self-financing solution")


def _simulate(days, funds, prices, weights, fee, resets):
    wealth = [F(1), 1 / (1 + fee)]
    balances = [wealth[-1] * w for w in weights]
    turnover = wealth[-1]
    for i, day in enumerate(days[1:], 1):
        for j, (_, _, cash, splits) in enumerate(funds.values()):
            balances[j] *= splits.get(day, 1) * F(prices[j][i] + cash.get(day, 0), prices[j][i-1])
        if i in resets:
            balances, traded = _trade(balances, weights, fee)
            turnover += traded
        wealth.append(sum(balances))
    drawdown = max(1 - value / max(wealth[:i+1]) for i, value in enumerate(wealth))
    vol = stdev(b / a - 1 for a, b in zip(wealth[1:], wealth[2:])) * 252**0.5
    return wealth, drawdown, vol, turnover, fee * turnover


class RebalanceBoundsTests(unittest.TestCase):
    days = ["2025-12-31", "2026-01-02", "2026-01-30", "2026-02-02", "2026-02-03"]

    def setUp(self):
        def path(*values):
            return dict(zip(self.days, values, strict=True))

        self.funds = {
            "A": (path(100, 52, 48, 55, 50), path(101, 54, 48, 54, 50),
                  {self.days[1]: 2, self.days[3]: 3}, {self.days[1]: F(2)}),
            "B": (path(30, 27, 31, 65, 67), path(30, 27, 32, 66, 65),
                  {self.days[2]: 1}, {self.days[3]: F(1, 2)}),
        }

    def test_all_64_quote_paths_across_simultaneous_splits_cash_and_resets(self):
        paths = [list(product(*[sorted({a[d], b[d]}) for d in self.days]))
                 for a, b, _, _ in self.funds.values()]
        for schedule, resets in ((Rebalance.MONTHLY, {1, 3}), (Rebalance.ANNUAL, {1}),
                                 (Rebalance.QUARTERLY, {1}), (Rebalance.BUY_AND_HOLD, set())):
            for fee in (0, 15, 100):
                out = _bounds(self.days, self.funds, schedule, fee)
                self.assertEqual(out["resets"], len(resets))
                rows = [_simulate(self.days, self.funds, prices, (F(2, 5), F(3, 5)), F(fee, 10000), resets)
                        for prices in product(*paths)]
                self.assertEqual(len(rows), 64)
                wealth, *stats = zip(*rows)
                ratios = [max(mark) / min(mark) for mark in zip(*wealth)]
                self.assertGreaterEqual(F(out["terminal_relative_bp"]), 10000 * (ratios[-1] - 1))
                self.assertGreaterEqual(F(out["peak_relative_bp"]), 10000 * (max(ratios) - 1))
                for values, key in zip(stats, ("drawdown", "annualized_volatility",
                                               "cumulative_turnover", "sum_of_fee_fractions"), strict=True):
                    self.assertGreaterEqual(F(out[key + "_change_bound_bp"]), 10000 * (max(values) - min(values)))

    def test_terminal_envelope_matches_exhaustive_shared_boundary_choices(self):
        # Brute force each quote path and every possible sequence of single
        # sleeves. This is the relaxed upper envelope, not a trading rule.
        choices = [list(product(*[sorted({a[d], b[d]}) for d in self.days]))
                   for a, b, _, _ in self.funds.values()]
        for frequency, switches in ((Rebalance.MONTHLY, {1, 3}), (Rebalance.QUARTERLY, {1}),
                                    (Rebalance.BUY_AND_HOLD, set())):
            maximum = F(1)
            for sleeves in product(range(2), repeat=1 + len(switches)):
                outcomes = []
                for quotes in product(*choices):
                    value, segment = F(1), 0
                    for i, day in enumerate(self.days[1:], 1):
                        j = sleeves[segment]
                        _, _, cash, splits = list(self.funds.values())[j]
                        value *= splits.get(day, 1) * F(quotes[j][i] + cash.get(day, 0), quotes[j][i-1])
                        segment += i in switches
                    outcomes.append(value)
                maximum = max(maximum, max(outcomes) / min(outcomes))
            rounded_up = F(-(-(maximum - 1) * 10**10 // 1), 10**6)
            self.assertEqual(F(_bounds(self.days, self.funds, frequency, 5)["terminal_relative_bp"]), rounded_up)

    def test_single_sleeve_reset_cannot_create_a_second_price_choice(self):
        a = dict.fromkeys(self.days, 100)
        b = {**a, self.days[1]: 150}
        for cash, expected in (({}, "0.000000"), ({self.days[1]: 10}, "312.500000")):
            result = _bounds(self.days, {"X": (a, b, cash, {})}, Rebalance.MONTHLY, 5)
            self.assertEqual(result["terminal_relative_bp"], expected)
            self.assertEqual(F(result["cumulative_turnover_change_bound_bp"]), 0)

    def test_identical_quotes_zero_even_with_fees(self):
        funds = {k: (a, a, c, s) for k, (a, _, c, s) in self.funds.items()}
        for f in Rebalance:
            out = _bounds(self.days, funds, f, 100)
            self.assertIsNone(out["peak_date"])
            self.assertTrue(all(F(v) == 0 for k, v in out.items() if k.endswith("_bp") and "fee_per_leg" not in k))

    def test_shared_cash_and_reset_quotes_are_symmetric_and_do_not_alter_inputs(self):
        a, b, cash, splits = self.funds["A"]
        result = _monthly_overlap(self.days, self.funds)
        self.assertEqual(result["shared_quote_assumption"], {"A": [self.days[1], self.days[3]]})
        self.assertLess(F(result["terminal_relative_bp"]),
                        F(_bounds(self.days, self.funds, Rebalance.MONTHLY, 5)["terminal_relative_bp"]))
        self.assertNotEqual(a[self.days[1]], b[self.days[1]])
        swapped = {k: (y, x, c, s) for k, (x, y, c, s) in self.funds.items()}
        self.assertEqual(_monthly_overlap(self.days, swapped), result)
        # A disputed opening price is outside this hypothetical resolution.
        self.assertGreater(F(_monthly_overlap(self.days, {"A": (a, b, cash, splits)})["terminal_relative_bp"]), 0)

    def test_final_reset_with_disputed_close_and_no_fee(self):
        a, b, c, s = self.funds["A"]
        days = self.days[:4]
        funds = {"A": ({d: a[d] for d in days}, {d: b[d] for d in days}, c, s)}
        result = _bounds(days, funds, Rebalance.MONTHLY, 0)
        self.assertEqual(result["resets"], 2)
        self.assertGreater(F(result["terminal_relative_bp"]), 0)
        self.assertEqual(F(result["sum_of_fee_fractions_change_bound_bp"]), 0)

    def test_malformed_calendar_paths_and_rates_fail_closed(self):
        a, b, c, s = self.funds["A"]
        for bad in ({}, {"A": ({}, b, c, s)}, {"A": (a, b, {self.days[0]: 3}, s)},
                    {"A": (a, b, c, {self.days[2]: 0})}, {"A": (a, {**b, self.days[3]: 0}, c, s)}):
            with self.assertRaises(ValueError):
                _bounds(self.days, bad, Rebalance.MONTHLY, 5)
        for fee in (1.5, -1, True, 101):
            with self.assertRaises(ValueError):
                _bounds(self.days, self.funds, Rebalance.MONTHLY, fee)
        for days in (self.days[::-1], self.days[:2]):
            with self.assertRaises(ValueError):
                _bounds(days, self.funds, Rebalance.MONTHLY, 5)
