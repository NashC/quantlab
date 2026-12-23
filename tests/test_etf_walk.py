"""Selection must be independent of the following year's performance."""
import json
from unittest import TestCase

from quantlab.etf_walk import evaluate
from quantlab.rotation_dates import sessions


class AnnualWalkTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = [day for day in sessions(dict(start_year=2021, end_year=2025))
                    if day >= "2021-01-01"]

    def setUp(self):
        self.paths = {
            key:[values[int(day[:4])-2021] for day in self.days]
            for key, values in {
                "benchmark":[12000, 18000, 19800, 24000, 26000],
                "B":[9000, 11000, 18000, 9000, 8500],
                "A":[12000, 14000, 7000, 21000, 22050],
            }.items()
        }

    def test_calendar_boundaries_and_rolling_training(self):
        report = evaluate(self.days, self.paths)
        json.dumps(report, allow_nan=False)
        folds = report["folds"]
        self.assertEqual([f["year"] for f in folds], [2023, 2024, 2025])
        self.assertEqual([f["winner"] for f in folds], ["A", "B", "A"])
        self.assertAlmostEqual(folds[0]["training_return"], .40)
        self.assertAlmostEqual(folds[0]["test_return"], -.50)
        self.assertAlmostEqual(folds[0]["benchmark_return"], .10)
        self.assertAlmostEqual(folds[1]["training_return"], 1.)
        self.assertAlmostEqual(folds[2]["test_return"], .05)

    def test_test_period_cannot_change_own_winner(self):
        for i,day in enumerate(self.days):
            if day >= "2023-01-01":
                self.paths["B"][i] = 100000
        self.assertEqual(evaluate(self.days,self.paths)["folds"][0]["winner"], "A")

    def test_tie_and_no_spliced_result(self):
        self.paths["B"] = self.paths["A"]
        report = evaluate(self.days,self.paths)
        self.assertTrue(all(row["winner"] == "A" for row in report["folds"]))
        self.assertEqual(set(report), {"folds", "limitations"})

    def test_incomplete_years_and_gaps(self):
        def years(indices):
            paths = {k:[p[i] for i in indices] for k,p in self.paths.items()}
            return [f["year"] for f in evaluate([self.days[i] for i in indices],paths)["folds"]]
        self.assertEqual(years(range(1,len(self.days)-1)), [2024])
        self.assertEqual(years(range(500)), [])
        self.assertEqual(years([i for i in range(len(self.days)) if i != 600]), [])

    def test_bad_wealth_rejected(self):
        self.paths["A"][77] = float("nan")
        with self.assertRaises(ValueError):
            evaluate(self.days,self.paths)

    def test_non_session_cannot_shift_calendar_boundaries(self):
        dates = list(self.days)
        dates[0] = "2021-01-01"
        with self.assertRaises(ValueError):
            evaluate(dates,self.paths)
