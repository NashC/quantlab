"""P22 paired estimates on invented SPY marks and the P19 monthly calendar."""

from decimal import Decimal as D, ROUND_UP, localcontext
import unittest
from unittest.mock import patch

from quantlab import forecast_model as model, strategy_walk as walk


def flat_panel(days):
    return {s: [dict(date=day, total_index="1", close="100", cash="0", split="1") for day in days]
            for s in ("SPY", "BIL")}


class ForecastModelTests(unittest.TestCase):
    def first_window(self):
        days = walk.sessions()
        i = days.index("2016-12-30")
        days = days[i - 63:i + 2]
        self.enterContext(patch.object(walk, "sessions", return_value=days))
        return flat_panel(days), walk.schedule(days, "volatility")

    def test_one_jump_geometric_weight_and_sample_correction(self):
        panel, slots = self.first_window()
        with localcontext() as ctx:
            ctx.prec = 65
            decay = D(".94")
            total = (1 - decay**63) / (1 - decay)
            squares = (1 - decay**126) / (1 - decay**2)
            for age in (0, 1, 62):
                with self.subTest(age=age):
                    # One +100% return. Its weighted population variance is p(1-p).
                    for row in panel["SPY"][63 - age:]:
                        row.update(close="200", total_index="2")
                    result, = model.predict(panel, slots)
                    p = decay**age / total
                    sigma = (252 * p * (1 - p) / (1 - squares / total**2)).sqrt()
                    self.assertAlmostEqual(D(result["ewma_vol"]), sigma, delta=D("1e-47"))
                    self.assertEqual(result["ewma_weight"], str((D(".10") / sigma).quantize(D("1e-12"))))
                    self.assertEqual(D(result["baseline_vol"]), 2)
                    self.assertEqual(result["baseline_weight"], "0.050000000000")

    def test_split_and_cash_are_economic_returns_and_rebasing_is_neutral(self):
        panel, slots = self.first_window()
        for row in panel["SPY"][61:]:
            row.update(close="50", total_index="1.02")
        panel["SPY"][61].update(split="2", cash="1")
        result, = model.predict(panel, slots)
        self.assertAlmostEqual(D(result["baseline_vol"]), D(".04"), delta=D("1e-45"))
        for row in panel["SPY"]:
            row["total_index"] = str(D(row["total_index"]) * 5)
        self.assertEqual(model.predict(panel, slots), [result])
        for key in ("split", "cash"):
            value = panel["SPY"][61].pop(key)
            with self.subTest(key=key), self.assertRaises(ValueError):
                model.predict(panel, slots)
            panel["SPY"][61][key] = value
        panel["SPY"][61]["cash"] = "0"
        with self.assertRaisesRegex(ValueError, "SPY gross return"):
            model.predict(panel, slots)

    def test_constant_nonzero_returns_and_low_risk_cap(self):
        panel, slots = self.first_window()
        for i, row in enumerate(panel["SPY"]):
            row.update(close=str(100 * 2**i), total_index=str(2**i))
        result, = model.predict(panel, slots)
        for name in ("baseline", "ewma"):
            self.assertEqual(D(result[name + "_vol"]), 0)
            self.assertEqual(result[name + "_weight"], "0.800000000000")
        panel["SPY"][63]["cash"] = "1"
        panel["SPY"][63]["total_index"] = str(2**63) + ".01"
        result, = model.predict(panel, slots)
        for name in ("baseline", "ewma"):
            self.assertGreater(D(result[name + "_vol"]), 0)
            self.assertEqual(result[name + "_weight"], "0.800000000000")

    def test_cash_split_and_decimal_context(self):
        panel, slots = self.first_window()
        panel["SPY"][62].update(close="50", split="2")
        panel["SPY"][63].update(close="50", cash="5", total_index="1.1")
        expected, = model.predict(panel, slots)
        self.assertAlmostEqual(D(expected["baseline_vol"]), D(".2"))
        self.assertEqual(expected["ewma_weight"], "0.258457631738")
        with localcontext() as ctx:
            ctx.prec = 3
            ctx.rounding = ROUND_UP
            self.assertEqual(model.predict(panel, slots), [expected])
        panel["SPY"][63]["cash"] = "0"
        with self.assertRaisesRegex(ValueError, "gross return"):
            model.predict(panel, slots)

    def test_p19_parity_and_no_fill_or_future_price_in_signal(self):
        days = walk.sessions()
        panel = flat_panel(days)
        slots = walk.schedule(days, "volatility")
        before = model.predict(panel, slots)
        self.assertEqual(len(before), 108)
        for row in panel["SPY"]:
            if row["date"] >= slots[50]["fill_date"]:
                row.update(close="65", total_index=".65")
        after = model.predict(panel, slots)
        self.assertEqual(before[:51], after[:51])
        for key in ("ewma_vol", "baseline_vol", "ewma_weight", "baseline_weight"):
            self.assertNotEqual(before[51][key], after[51][key])
        p19 = walk.decisions(panel["SPY"], dict(fills=slots, lookback=63, rule="volatility"))
        for forecast, slot, baseline in zip(after, slots, p19, strict=True):
            self.assertEqual(forecast, dict(slot, baseline_vol=baseline["statistic"],
                                            baseline_weight=baseline["spy_weight"],
                                            ewma_vol=forecast["ewma_vol"], ewma_weight=forecast["ewma_weight"]))
        # Dates alone suffice after the last signal.
        for row in panel["SPY"]:
            if row["date"] >= slots[-1]["fill_date"]:
                row.pop("total_index")
                row.pop("close")
        self.assertEqual(model.predict(panel, slots), after)

    def test_missing_history_and_timing_changes_fail(self):
        panel, slots = self.first_window()
        for key, position in (("window_start", 1), ("signal_date", 62), ("fill_date", 63)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "window or fill"):
                model.predict(panel, [dict(slots[0], **{key: panel["SPY"][position]["date"]})])
        with self.assertRaisesRegex(ValueError, "schedule"):
            model.predict(panel, [])
        panel["SPY"][10].pop("total_index")
        with self.assertRaisesRegex(ValueError, "decimal"):
            model.predict(panel, slots)
        panel["SPY"].pop(10)
        with self.assertRaisesRegex(ValueError, "sessions"):
            model.predict(panel, slots)

    def test_raw_second_moment_rejects_wrong_forecast_even_with_unchanged_target(self):
        panel, slots = self.first_window()
        for estimator, field in ((model, "_ewma"), (model.strategy_rules, "signal")):
            for wrong in ((D(".01"), D(".8")), (D(0), D(".7"))):
                with self.subTest(field=field, wrong=wrong), patch.object(estimator, field, return_value=wrong):
                    with self.assertRaisesRegex(ValueError, "volatility|target"):
                        model.predict(panel, slots)
