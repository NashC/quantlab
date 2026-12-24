from unittest import TestCase

from quantlab import etf_forward_grid as grid


class ForwardTests(TestCase):
    def test_selection_uses_only_previous_two_years(self):
        calls = []
        def run(start,end,width,schedule):
            calls.append((start,end))
            wealth = (width if end[:4]=="2023" else -width)+10000
            return dict(strategy=dict(ending_wealth=wealth),reset=dict(ending_wealth=10000))
        folds = grid.evaluate(grid.etf_walk._calendar(2022,2025),run)["folds"]
        self.assertEqual([f["winner"]["lookback"] for f in folds],[252,63])
        self.assertEqual(folds[0]["winner"]["frequency"],"monthly")
        self.assertEqual(folds[0]["strategy"]["ending_wealth"],9748)
        self.assertEqual(len(calls),14)
        for i,f in enumerate(folds):
            self.assertLess(f["train_end"],f["test_start"])
            self.assertEqual(calls[i*7:i*7+6],[(f["train_start"],f["train_end"])]*6)
            self.assertEqual(calls[i*7+6],(f["test_start"],f["test_end"]))

    def test_missing_session_and_partial_years_fail(self):
        days = grid.etf_walk._calendar(2023,2025)
        for dates in (days[1:],days[:-1],days[:10]+days[11:]):
            with self.assertRaises(ValueError):
                grid.evaluate(dates,None)
