from datetime import date, timedelta
import unittest

from quantlab.gold_market_rebuild import calendar, observations, signals


class MarketRebuild(unittest.TestCase):
    def test_equal_size_calendar_has_different_dates(self):
        days = ["2020-04-10", "2020-04-16", "2020-07-27", "2020-09-04", "2020-09-07"]
        self.assertEqual(calendar(days, "BK"), ["2020-04-10", "2020-04-13", "2020-04-14",
                                               "2020-04-15", "2020-04-16"])
        with self.assertRaises(ValueError):
            calendar(["2021-01-01"], "RO")

    def test_missing_new_day_breaks_chain(self):
        days = ["2020-04-10", "2020-04-16"]
        bar = [10, 10, 50, 9, False, False, 0]
        raw = dict.fromkeys(days, bar)
        _, clean = observations(raw, set(), calendar(days, "BK"), days, ({}, {}))
        self.assertEqual(clean, {0: 0})

    def test_closure_bridge_and_conflict(self):
        days = ["2020-01-10", "2020-01-13", "2020-01-14"]
        bars = {days[0]: [10, 10, 100, 9, False, False, 0],
                days[2]: [11, 11, 100, 3, False, False, None]}
        def run(events):
            return observations(bars, events, days[::2], days, ({}, {}))[1]
        self.assertAlmostEqual(run(set())[1], .1)
        self.assertEqual(run({days[-1]}), {0: 0})
        bars[days[1]] = bars[days[0]]
        self.assertEqual(run(set()), {0: 0})

    def test_signal_uses_only_preceding_sessions(self):
        days = [(date(2012, 1, 1)-timedelta(days=k)).isoformat() for k in range(252, -1, -1)]
        clean = dict.fromkeys(range(252), .001)
        def run():
            return signals(days, {1: ({}, clean)}, {1: "ABC"}, set())
        before = run()
        self.assertAlmostEqual(before[days[-1], 1][0], 1.001**63-1)
        clean[252] = .9
        self.assertEqual(run(), before)
        del clean[0]
        self.assertEqual(run(), {})

    def test_no_sessions_outside_supplied_period(self):
        days = ["2018-01-03", "2018-01-04"]
        self.assertEqual(calendar(days, "BK"), days)

    def test_unknown_review_flags_are_not_clean(self):
        day = "2020-02-03"
        for flags in ((False, None), (None, False)):
            _, clean = observations({day: [1, 1, 10, 9, *flags, 0]}, set(), [day], [day], ({}, {}))
            self.assertFalse(clean)
