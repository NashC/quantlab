"""The rehearsal uses one price per shared observation, at both costs."""

import unittest
from decimal import Decimal, localcontext
from unittest.mock import patch

from quantlab import decision_sensitivity as sensitivity
from quantlab.contracts import DataKind


class DecisionSensitivityTests(unittest.TestCase):
    def test_shared_quote_moves_both_portfolios(self):
        result = sensitivity.rehearse()
        self.assertEqual(result["data_kind"], "synthetic")
        self.assertIsNone(result["historical_decision"])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["observed_outcomes"], ["keep_passive", "worth_observation"])
        self.assertEqual(result["paired_paths"], 4)
        self.assertEqual(result["primary"]["conservative_screen"], "INCONCLUSIVE")
        self.assertNotIn("conservative_screen", result["context"])
        self.assertEqual([row["decision_changes"] for row in result["influential_observations"]], [1, 1])
        for fee, section in ((5, "primary"), (15, "context")):
            with localcontext() as ctx:
                ctx.prec = 64
                actual = result[section]["drawdown_relief"]
                # The SPY weight difference is 20 points. Both arms get the
                # SAME 24% or 26% fall relative to entry, plus the common fee.
                for rate, loss in zip(actual, (480, 520), strict=True):
                    self.assertLess(abs(rate - Decimal(loss) / (10000 + fee)), Decimal("1e-47"))

    def test_inclusive_thresholds_without_display_rounding(self):
        def screen(*cases):
            rows = [dict(drawdown_relief=Decimal(a), growth_cost=Decimal(b)) for a, b in cases]
            return sensitivity._range(rows, sensitivity.study_registration.protocol())["conservative_screen"]
        self.assertEqual(screen((".05", ".01")), "ALL_MEET")
        self.assertEqual(screen((".04999999999999999999999", ".01")), "ALL_MISS")
        self.assertEqual(screen((".05", ".01000000000000000000001")), "ALL_MISS")
        # Each path misses a different threshold. Marginal bounds cannot show a reversal.
        self.assertEqual(screen((".04", "0"), (".06", ".02")), "INCONCLUSIVE")
        for cases in ([], [("NaN", "0")]):
            with self.assertRaises(ValueError):
                screen(*cases)

    def test_no_market_rehearsal(self):
        with patch.object(sensitivity, "_fixture") as fixture, patch.object(sensitivity.market_study, "_scenarios") as run:
            fixture.return_value.manifest.data_kind = DataKind.MARKET
            with self.assertRaisesRegex(ValueError, "synthetic"):
                sensitivity.rehearse()
            run.assert_not_called()
