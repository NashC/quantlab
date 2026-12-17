"""Hand-computed P19 signals on synthetic total-return levels."""

from decimal import Decimal as D, ROUND_UP, localcontext
import unittest

from quantlab.strategy_rules import LOOKBACK, signal


class StrategyRuleTests(unittest.TestCase):
    def test_momentum_sign_and_window(self):
        # The extra first observation must not enter the trailing 252 returns.
        history = (D(200), D(100)) + (D(80),) * 251
        for end, change, weight in (("110", "0.1", "0.8"), ("100", "0", "0"), ("99", "-0.01", "0")):
            with self.subTest(end=end):
                result = signal("momentum", history + (D(end),))
                self.assertEqual(result, (D(change), D(weight)))
                self.assertEqual(result[1].as_tuple().exponent, -12)

    def test_volatility_one_shock_and_quiet_days(self):
        # One jump r and 62 zeros have sample variance r² / 63.
        # Annualized sigma = 2 |r|, independent of the jump's position.
        for jump in (1, 21, 63):
            history = (D(20),) + (D(1),) * jump + (D(2),) * (64 - jump)
            sigma, weight = signal("volatility", history)
            self.assertAlmostEqual(sigma, D(2), delta=D("1e-47"))
            self.assertEqual(weight, D("0.050000000000"))
        loss = (D(2),) + (D(1),) * 63
        self.assertEqual(signal("volatility", loss)[1], D("0.1"))

    def test_low_or_constant_volatility_caps_exposure(self):
        for history in ((D(10),) * 64, tuple(D(2 ** i) for i in range(64))):
            self.assertEqual(signal("volatility", history), (D(0), D("0.8")))
        sigma, weight = signal("volatility", (D(100),) + (D(101),) * 63)
        self.assertAlmostEqual(sigma, D("0.02"), delta=D("1e-47"))
        self.assertEqual(weight, D("0.8"))

    def test_deterministic_rounding_under_caller_context(self):
        history = (D(100),) + (D(130),) * 63
        expected = signal("volatility", history)
        self.assertEqual(expected[1], D("0.166666666667"))
        with localcontext() as context:
            context.prec = 3
            context.rounding = ROUND_UP
            self.assertEqual(signal("volatility", history), expected)
            tiny_gain = (D(1),) * 252 + (D("1.00000000000000001"),)
            self.assertEqual(signal("momentum", tiny_gain), (D("1e-17"), D("0.8")))

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            signal("other", (D(1),) * 253)
        for rule, n in LOOKBACK.items():
            with self.assertRaises(ValueError):
                signal(rule, (D(1),) * n)
            for bad in (D(0), D(-1), D("NaN"), D("sNaN"), D("Infinity"), 1.0, None):
                with self.subTest(rule=rule, bad=bad), self.assertRaises(ValueError):
                    signal(rule, (D(1), bad) + (D(1),) * (n - 1))
