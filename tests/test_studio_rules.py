import unittest
from decimal import Decimal as D
from unittest.mock import patch

from quantlab import momentum_cases, strategy_walk, studio_rules
from quantlab.codec import json_bytes
from test_strategy_walk import fixture


SPEC = dict(schema=1, symbol="SPY", reserve="BIL", signal="momentum", lookback=252,
            cap_pct=80, fee_bp=5, rebalance="monthly", fill="next_close")


class StudioRuleTests(unittest.TestCase):
    def test_strict_settings(self):
        self.assertEqual(studio_rules.validate(SPEC), SPEC)
        for key, value in (("schema", True), ("symbol", "BIL"), ("signal", "custom"),
                           ("reserve", "SHY"), ("lookback", 63.0), ("lookback", 21),
                           ("cap_pct", 0), ("cap_pct", 101), ("fee_bp", True),
                           ("fee_bp", -1), ("fee_bp", 101), ("rebalance", "weekly"),
                           ("fill", "same_close"), ("extra", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                studio_rules.validate(dict(SPEC, **{key: value}))
        with self.assertRaises(ValueError):
            studio_rules.validate({})

    def test_exact_p56_and_independent_checks(self):
        panel = fixture(strategy_walk.sessions())
        original, accounts = momentum_cases.evaluate(panel, "SPY")
        targets, actual = studio_rules.evaluate(panel, SPEC)
        self.assertEqual(len(targets), 108)
        self.assertEqual(list(map(str, targets.values())), list(map(str, original.values())))
        self.assertEqual(json_bytes(actual), json_bytes(accounts["5"]))
        with patch.dict(targets, {"2017-01-03": D(0)}), self.assertRaises(ValueError):
            studio_rules._verify(panel, SPEC, targets, actual)
        actual["monthly"][0]["cost_usd"] = "0"
        with self.assertRaises(ValueError):
            studio_rules._verify(panel, SPEC, targets, actual)

    def test_alternate_settings_and_calendar(self):
        panel = fixture(strategy_walk.sessions())
        panel["GLD"] = panel.pop("SPY")
        spec = dict(SPEC, symbol="GLD", cap_pct=65, fee_bp=0, lookback=63)
        targets, accounts = studio_rules.evaluate(panel, spec)
        self.assertEqual(targets["2017-01-03"], D(".65"))
        self.assertEqual(targets["2017-02-01"], 0)
        self.assertEqual(targets["2018-02-01"], D(".65"))
        self.assertEqual(D(accounts["benchmark"][0]["cost_usd"]), 0)
        self.assertEqual(D(accounts["monthly"][0]["sleeves"]["GLD"]["weight"]), D(".65"))
        panel["BIL"].pop()
        with self.assertRaises(ValueError):
            studio_rules.evaluate(panel, spec)

    def test_rule_specific_settings(self):
        for overrides in (dict(signal="volatility"), dict(signal="trend", target_pct=10),
                          dict(target_pct=10), dict(signal="volatility", target_pct=True),
                          dict(signal="volatility", target_pct=0), dict(signal="volatility", target_pct=51),
                          dict(symbol="../ETF"), dict(symbol="ETF "), dict(symbol="spy"), dict(symbol="")):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                studio_rules.validate(dict(SPEC, **overrides))

    def test_trend_and_volatility_use_prior_close_only(self):
        panel = fixture(strategy_walk.sessions())
        panel["TLT"] = panel.pop("SPY")
        # The final warm-up level doubles and the entry close halves.
        # A single +100% return in 63 sessions has 200% annualized sample volatility.
        spec = dict(SPEC, symbol="TLT", signal="volatility", lookback=63, target_pct=10)
        targets, accounts = studio_rules.evaluate(panel, spec)
        self.assertEqual(targets["2017-01-03"], D("0.05"))
        self.assertEqual(targets["2017-06-01"], D("0.8"))
        with patch.dict(targets, {"2017-01-03": D(".051")}), self.assertRaises(ValueError):
            studio_rules._verify(panel, spec, targets, accounts)
        targets, _ = studio_rules.evaluate(panel, dict(SPEC, symbol="TLT", signal="trend", lookback=63))
        self.assertEqual(targets["2017-01-03"], D("0.8"))
        self.assertEqual(targets["2017-02-01"], 0)
        self.assertEqual(targets["2017-06-01"], 0)  # Equal to the mean.
