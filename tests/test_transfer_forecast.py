"""P24.2 fixed-rule comparisons on invented prices and actions."""

from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import forecast_accuracy, forecast_model, strategy_walk, transfer_forecast
from quantlab.codec import json_bytes


class TransferForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = strategy_walk.sessions()
        cls.slots = strategy_walk.policy("volatility", "a" * 64)["fills"]

    def panel(self, symbol):
        panel = {
            name: [dict(date=day, close="100", total_index="1", total_return="0" if i else None,
                        cash="0" if i else None, split="1" if i else None)
                   for i, day in enumerate(self.days)]
            for name in (symbol, "BIL")
        }
        # Split just before the first decision, earn 10% cash on signal day,
        # lose half at the fill and earn 20% at the following fill.
        for row in panel[symbol]:
            day = row["date"]
            if day == "2016-12-29":
                row.update(close="50", split="2")
            elif day == "2016-12-30":
                row.update(close="50", cash="5", total_return="0.1", total_index="1.1")
            elif day >= "2017-01-03":
                row.update(close="25", total_index="0.55" if day < "2017-02-01" else "0.66")
                if day == "2017-01-03":
                    row.update(total_return="-0.5")
                elif day == "2017-02-01":
                    row.update(cash="5", total_return="0.2")
        return panel

    def test_identical_inputs_reproduce_p22_on_each_named_pair(self):
        spy = self.panel("SPY")
        predictions = forecast_model.predict(spy, self.slots)
        accuracy = forecast_accuracy.evaluate(spy, predictions)
        expected = json_bytes(dict(predictions=predictions, accuracy=accuracy))
        self.assertEqual(predictions[0]["ewma_weight"], "0.258457631738")
        self.assertEqual(D(predictions[0]["baseline_vol"]), D(".2"))
        first = accuracy["windows"][0]
        self.assertEqual(first["return_count"], 20)
        self.assertAlmostEqual(D(first["realized_vol"]), D(".2") * (D(252)/20).sqrt(), places=25)
        self.assertEqual((len(predictions), len(accuracy["windows"])), (108, 107))
        self.assertEqual(accuracy["excluded_fill_date"], "2025-12-01")
        for symbol in ("SPY", "QQQ", "GLD", "EFA"):
            with self.subTest(symbol=symbol):
                panel = self.panel(symbol)
                result = transfer_forecast.evaluate(panel, symbol, self.slots)
                self.assertEqual(json_bytes(result), expected)
                self.assertEqual(set(panel), {symbol, "BIL"})

    def test_shock_at_fill_cannot_change_its_prediction_or_earlier_scores(self):
        panel = self.panel("QQQ")
        before = transfer_forecast.evaluate(panel, "QQQ", self.slots)
        i = self.days.index(self.slots[50]["fill_date"])
        panel["QQQ"][i].update(total_return="1")
        for row in panel["QQQ"][i:]:
            row.update(close="50", total_index="1.32")
        after = transfer_forecast.evaluate(panel, "QQQ", self.slots)
        self.assertEqual(before["predictions"][:51], after["predictions"][:51])
        self.assertNotEqual(before["predictions"][51], after["predictions"][51])
        old, new = (report["accuracy"]["windows"] for report in (before, after))
        self.assertEqual(old[:49], new[:49])
        self.assertNotEqual(old[49], new[49])
        self.assertEqual(old[50], new[50])

    def test_reject_other_symbols_or_changed_timing(self):
        panel = self.panel("GLD")
        for symbol in ("BIL", "IEF", "SPY"):
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                transfer_forecast.evaluate(panel, symbol, self.slots)
        shifted = [dict(self.slots[0], signal_date="2017-01-03"), *self.slots[1:]]
        for slots in (self.slots[:-1], shifted):
            with self.assertRaisesRegex(ValueError, "schedule|window"):
                transfer_forecast.evaluate(panel, "GLD", slots)
        panel["BIL"].pop(10)
        with self.assertRaisesRegex(ValueError, "sessions"):
            transfer_forecast.evaluate(panel, "GLD", self.slots)

    def test_raw_terms_audited_for_predictions_and_realizations(self):
        panel = self.panel("EFA")
        panel["EFA"][self.days.index("2016-12-30")]["cash"] = "0"
        with self.assertRaisesRegex(ValueError, "EFA gross return"):
            transfer_forecast.evaluate(panel, "EFA", self.slots)
        with patch.object(forecast_accuracy, "variance", return_value=D(0)):
            with self.assertRaisesRegex(ValueError, "realized volatility from raw actions"):
                transfer_forecast.evaluate(self.panel("EFA"), "EFA", self.slots)
