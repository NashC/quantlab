"""P20 fixed stress cases, delayed executions and two-leg trading costs."""

from decimal import Decimal
import unittest
from unittest.mock import patch

from quantlab import strategy_rules, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.robust_cases import cases, targets
from quantlab.strategy_account import ledger


def panel():
    days = strategy_walk.sessions()
    out = {}
    for symbol in ("SPY", "BIL"):
        prices = [Decimal(100) if symbol == "BIL" else Decimal(100 * 2 ** ((i // 89) % 3))
                  for i in range(len(days))]
        out[symbol] = [
            dict(date=day, close=str(price), total_index=str(price / 100),
                 cash="0" if i else None, split="1" if i else None,
                 total_return=str(price / prices[i - 1] - 1) if i else None)
            for i, (day, price) in enumerate(zip(days, prices, strict=True))
        ]
    return out


class RobustnessCaseTests(unittest.TestCase):
    def test_default_ledgers_reproduce_original_p19(self):
        # Hashes of synthetic ledgers generated at ef7bca2 before the P20 cost extension.
        hashes = {
            "momentum": "015c58ae1f265ff700d0e5cf5fa34a542ef3814947895b2719e19ed453ae33e1",
            "volatility": "b49328ed258e54ba629f8e8c6093de5ab33eafe55d0a6e295377c2d218601fe9",
        }
        data = panel()
        for rule, expected in hashes.items():
            orders = targets(data, rule, cases(rule)["base"])
            result = ledger(data, orders, fee_bp="5", slippage_bp="0")
            self.assertEqual(digest(json_bytes(result)), expected)
            self.assertEqual(len(result), 2262)

    def test_case_matrix_and_fill_dates(self):
        data = panel()
        dates = strategy_walk.sessions()
        for rule, windows in (("momentum", [252, 126, 189]), ("volatility", [63, 42, 126])):
            settings = cases(rule)
            self.assertEqual([v["lookback"] for v in settings.values()], windows + [windows[0]] * 4)
            orders = {k: targets(data, rule, v) for k, v in settings.items()}
            self.assertEqual(len(orders), 7)
            for key, values in orders.items():
                self.assertEqual(next(iter(values)), "2017-01-03")
                self.assertEqual(len(values), 36 if key == "quarterly" else 108)
                self.assertEqual(settings[key]["fee_bp"], "5")
                self.assertEqual(settings[key]["slippage_bp"], "10" if key in ("cost", "combined") else "0")
                self.assertTrue(all(0 <= w <= Decimal(".8") for w in values.values()))
            self.assertEqual(orders["quarterly"], {k: w for k, w in orders["base"].items()
                                                   if k[5:7] in {"01", "04", "07", "10"}})
            self.assertEqual(orders["base"], orders["cost"])
            self.assertEqual(orders["delay"], orders["combined"])
            shifted = {dates[dates.index(d) + int(i > 0)]: w
                       for i, (d, w) in enumerate(orders["base"].items())}
            self.assertEqual(orders["delay"], shifted)

    def test_delayed_signal_does_not_see_more_data(self):
        # Both shocks (normal fill and delayed fill) occur after the signal.
        data = panel()
        dates = strategy_walk.sessions()
        for rule in ("momentum", "volatility"):
            settings = cases(rule)["delay"]
            before = targets(data, rule, settings)
            shocked = panel()
            for day in ("2017-02-01", "2017-02-02"):
                shocked["SPY"][dates.index(day)]["total_index"] = "999"
            after = targets(shocked, rule, settings)
            self.assertEqual(after["2017-02-02"], before["2017-02-02"])

    def test_lookbacks_and_fail_closed(self):
        for bad in (True, 0, -3, 1, 5.0, "42"):
            with self.assertRaises(ValueError):
                strategy_rules.signal("volatility", (Decimal(1),) * 64, lookback=bad)
        for n in (42, 126):
            levels = (Decimal(1),) * n + (Decimal(2),)
            sigma, weight = strategy_rules.signal("volatility", levels, lookback=n)
            expected = (Decimal(252) / n).sqrt()
            self.assertAlmostEqual(sigma, expected, delta=Decimal("1e-26"))
            self.assertEqual(weight, (Decimal(".10") / expected).quantize(Decimal("1e-12")))
        data = panel()
        base = cases("momentum")["base"]
        for invalid in (dict(base, delay=True), dict(base, fee_bp=5), dict(base, lookback=253),
                        dict(base, frequency="annual"), dict(base, slippage_bp="8")):
            with self.assertRaises(ValueError):
                targets(data, "momentum", invalid)
        days = strategy_walk.sessions()
        cut = days.index("2025-12-01") + 1
        partial = {s: rows[:cut] for s, rows in data.items()}
        with self.assertRaisesRegex(ValueError, "panel"):
            targets(partial, "momentum", base)
        with patch.object(strategy_walk, "sessions", return_value=days[:cut]):
            with self.assertRaisesRegex(ValueError, "Delayed order"):
                targets(partial, "momentum", cases("momentum")["delay"])

    def test_fee_and_slippage_on_both_legs(self):
        days = ["2017-01-03", "2017-01-04", "2017-01-05"]
        rows = [dict(date=d, close="100", total_index="1", split="1" if i else None,
                     cash="0" if i else None, total_return="0" if i else None) for i, d in enumerate(days)]
        data = {"SPY": rows, "BIL": rows}
        orders = {days[0]: Decimal(1), days[2]: Decimal(0)}
        for fee, slip in (("5", "10"), ("0", "0"), ("0.5", "1.75")):
            entry, hold, switch = ledger(data, orders, fee_bp=fee, slippage_bp=slip)
            rate = (Decimal(fee) + Decimal(slip)) / 10000
            bought = Decimal(10000) / (1 + rate)
            after = bought * (1 - rate) / (1 + rate)
            self.assertAlmostEqual(Decimal(entry["wealth_usd"]), bought)
            self.assertEqual(Decimal(hold["cost_usd"]), 0)
            self.assertAlmostEqual(Decimal(switch["wealth_usd"]), after)
            self.assertAlmostEqual(Decimal(switch["fees_usd"]), (bought + after) * Decimal(fee) / 10000)
            self.assertAlmostEqual(Decimal(switch["slippage_usd"]), (bought + after) * Decimal(slip) / 10000)
        for fee, slip in (("9999", "1"), ("0", "-1"), ("NaN", "1"), (None, "0"), ("1", 0.5)):
            with self.assertRaises(ValueError):
                ledger(data, orders, fee_bp=fee, slippage_bp=slip)
