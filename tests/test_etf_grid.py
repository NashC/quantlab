from unittest import TestCase

from quantlab.etf_grid import summarize


class GridTests(TestCase):
    def setUp(self):
        self.rows = []
        for width in (63, 126, 252):
            for schedule in ("monthly", "quarterly"):
                index = len(self.rows)
                self.rows.append(dict(lookback=width, frequency=schedule,
                                      account=dict(ending_wealth=80+10*index, cagr=(index-2)/10,
                                                   max_drawdown=(6-index)/10),
                                      baseline=dict(ending_wealth=100 if schedule=="monthly" else 120)))

    def test_schedule_matched_wins_ties_and_even_median(self):
        self.assertEqual(summarize(self.rows[::-1]),
                         dict(complete=True, count=6, wins=2, worst_drawdown=.6,
                              min_cagr=-.2, median_cagr=.05, max_cagr=.3))

    def test_failed_and_omitted_cases_hide_statistics(self):
        failed = dict(lookback=63, frequency="monthly", error="Missing data")
        for rows in (self.rows[1:], self.rows[1:]+[failed], []):
            self.assertEqual(summarize(rows), dict(complete=False, count=5 if rows else 0,
                             wins=None, worst_drawdown=None, min_cagr=None, median_cagr=None,
                             max_cagr=None))

    def test_no_replacements_or_invalid_metrics(self):
        original = self.rows[0]
        for changes in (dict(lookback=126), dict(frequency="daily"), dict(error="failed"),
                        dict(baseline={}), dict(baseline=dict(ending_wealth=float("nan"))),
                        dict(account=dict(original["account"], max_drawdown=-.4))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                summarize([dict(original, **changes)]+self.rows[1:])
