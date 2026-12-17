"""P22 offline accuracy, holding intervals and paired comparisons."""

from decimal import Decimal as D, localcontext
import json
import unittest

from quantlab import forecast_accuracy, strategy_walk
from quantlab.codec import json_bytes


class ForecastAccuracyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = strategy_walk.sessions()
        cls.positions = {day: i for i, day in enumerate(cls.days)}

    def setUp(self):
        self.panel = {}
        for symbol in ("SPY", "BIL"):
            self.panel[symbol] = [
                dict(date=day, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None)
                for i, day in enumerate(self.days)
            ]
        self.forecasts = [
            dict(slot, baseline_vol="0.1", ewma_vol="0.1", baseline_weight="0.8", ewma_weight="0.8")
            for slot in strategy_walk.schedule(self.days, "volatility")
        ]

    def evaluate(self):
        return forecast_accuracy.evaluate(self.panel, self.forecasts)

    def test_exact_holding_boundaries_cash_and_split(self):
        # Lose half at entry, split the next day, earn 4% in cash, then
        # gain 10% into the February fill. Only the latter two affect sigma.
        for row in self.panel["SPY"]:
            day = row["date"]
            if day == "2017-01-03":
                row.update(close="50", total_index="0.5", total_return="-0.5")
            elif day == "2017-01-04":
                row.update(close="25", split="2", total_index="0.5")
            elif "2017-01-05" <= day < "2017-02-01":
                row.update(close="25", total_index="0.52")
                if day == "2017-01-05":
                    row.update(cash="1", total_return="0.04")
            elif day >= "2017-02-01":
                row.update(close="27.5", total_index="0.572")
                if day == "2017-02-01":
                    row.update(total_return="0.1")
        self.forecasts[0].update(baseline_vol="0.2", ewma_vol="0.5")
        report = self.evaluate()
        windows = report["windows"]
        first = windows[0]
        self.assertEqual(first["signal_date"], "2016-12-30")
        self.assertEqual(first["fill_date"], "2017-01-03")
        self.assertEqual(first["next_fill_date"], "2017-02-01")
        self.assertEqual(first["return_count"], 20)
        with localcontext() as ctx:
            ctx.prec = 60
            sigma = ((D("0.0116") - D("0.14")**2 / 20) * 252 / 19).sqrt()
            self.assertAlmostEqual(D(first["realized_vol"]), sigma, delta=D("1e-48"))
            for model, forecast in (("baseline", D("0.2")), ("ewma", D("0.5"))):
                self.assertEqual(D(first[f"{model}_vol"]), forecast)
                self.assertAlmostEqual(D(first[f"{model}_error"]), forecast - sigma, delta=D("1e-48"))
                self.assertAlmostEqual(D(first[f"{model}_abs_error"]), abs(forecast - sigma), delta=D("1e-48"))
            self.assertAlmostEqual(D(first["abs_error_diff"]), D("0.7") - 2 * sigma, delta=D("1e-48"))
        self.assertTrue(all(D(w["realized_vol"]) == 0 for w in windows[1:]))
        self.assertEqual(report["forecast_count"], 108)
        self.assertEqual(report["completed_count"], 107)
        self.assertEqual(len(windows), 107)
        self.assertEqual(windows[-1]["fill_date"], "2025-11-03")
        self.assertEqual(windows[-1]["next_fill_date"], "2025-12-01")
        self.assertEqual(report["excluded_fill_date"], "2025-12-01")
        self.assertEqual([w["next_fill_date"] for w in windows[:-1]], [w["fill_date"] for w in windows[1:]])
        self.assertEqual(sum(w["return_count"] for w in windows),
                         self.positions["2025-12-01"] - self.positions["2017-01-03"])

        # The final forecast and later moves do not enter accuracy.
        self.forecasts[-1].update(ewma_vol="99")
        self.panel["SPY"][-1].update(close="55", total_index="1.144", total_return="1")
        with localcontext() as ctx:
            ctx.prec = 6
            self.assertEqual(json_bytes(self.evaluate()), json_bytes(report))

    def test_equal_month_weights_fill_year_and_concentration(self):
        # Flat realized series. EWMA wins all twelve 2017 forecasts,
        # including the December period ending in 2018, and loses one in 2018.
        for prediction in self.forecasts[:12]:
            prediction["baseline_vol"] = "0.2"
        self.forecasts[12]["ewma_vol"] = "0.3"
        result = self.evaluate()
        self.assertEqual(json.loads(json.dumps(result)), result)
        overall = result["overall"]
        self.assertEqual(overall["window_count"], 107)
        self.assertEqual((overall["ewma_wins"], overall["ties"], overall["baseline_wins"]), (12, 94, 1))
        self.assertAlmostEqual(D(overall["baseline_mae"]), D("11.9") / 107)
        self.assertAlmostEqual(D(overall["ewma_mae"]), D("10.9") / 107)
        self.assertAlmostEqual(D(overall["baseline_rmse"]), (D("1.43") / 107).sqrt())
        self.assertAlmostEqual(D(overall["ewma_rmse"]), (D("1.15") / 107).sqrt())
        self.assertAlmostEqual(D(overall["mae_diff"]), D(-1) / 107)
        annual = result["by_fill_year"]
        self.assertEqual(list(annual), [str(y) for y in range(2017, 2026)])
        self.assertEqual(annual["2017"]["ewma_wins"], 12)
        self.assertEqual(D(annual["2017"]["mae_diff"]), D("-0.1"))
        self.assertEqual(annual["2018"]["baseline_wins"], 1)
        self.assertAlmostEqual(D(annual["2018"]["ewma_rmse"]), (D("0.20") / 12).sqrt())
        self.assertEqual(annual["2025"]["ties"], 11)
        omissions = result["leave_one_year_out"]
        self.assertEqual(omissions.keys(), annual.keys())
        self.assertEqual(omissions["2017"]["window_count"], 95)
        self.assertAlmostEqual(D(omissions["2017"]["mae_diff"]), D("0.2") / 95)
        self.assertAlmostEqual(D(omissions["2018"]["mae_diff"]), D("-1.2") / 95)
        self.assertEqual(omissions["2025"]["window_count"], 96)
        self.assertAlmostEqual(D(omissions["2025"]["mae_diff"]), D(-1) / 96)

    def test_missing_or_misaligned_forecast_cannot_extend_a_window(self):
        for index in (0, 16, -1):
            shortened = self.forecasts.copy()
            shortened.pop(index)
            with self.assertRaisesRegex(ValueError, "all monthly"):
                forecast_accuracy.evaluate(self.panel, shortened)
        for key in ("window_start", "signal_date", "fill_date"):
            changed = self.forecasts.copy()
            changed[1] = dict(changed[1], **{key: changed[0][key]})
            with self.assertRaisesRegex(ValueError, "timing"):
                forecast_accuracy.evaluate(self.panel, changed)

    def test_incomplete_or_inconsistent_panel(self):
        for symbol in ("SPY", "BIL"):
            rows = self.panel[symbol]
            missing = rows.pop(self.positions["2018-04-12"])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                self.evaluate()
            rows.insert(self.positions["2018-04-12"], missing)
        row = self.panel["SPY"][self.positions["2017-02-01"]]
        for key, value in (("total_index", "1.001"), ("cash", "1"), ("split", "2"),
                           ("total_return", None), ("total_return", "0.1")):
            original = row[key]
            row[key] = value
            with self.assertRaisesRegex(ValueError, "Inconsistent|Missing"):
                self.evaluate()
            row[key] = original

    def test_bad_forecasts_even_on_incomplete_last_window(self):
        for value in ("-0.01", "NaN", "Infinity", None, 0.25):
            self.forecasts[-1]["ewma_vol"] = value
            with self.assertRaises(ValueError):
                self.evaluate()
