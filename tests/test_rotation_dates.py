from datetime import date
from unittest import TestCase

from quantlab import rotation_dates, rotation_account, rotation_audit, rotation_rules, strategy_walk
from quantlab.calendar import xnys
from test_strategy_walk import fixture


class RotationDatesTests(TestCase):
    spec = dict(schema=1, symbols=["QQQ", "SPY"], equities=["QQQ", "SPY"], lookback=252,
                frequency="monthly", top_n=1, equity_cap_pct=70, fee_bp=5)

    def test_default_unchanged(self):
        self.assertEqual(rotation_dates.sessions(self.spec), strategy_walk.sessions())
        self.assertEqual(rotation_dates.entry(self.spec), "2017-01-03")
        self.assertEqual(rotation_rules.validate(self.spec), self.spec)

    def test_year_edges(self):
        for start, end in [(2011, 2025), (2013, 2013), (2023, 2025), (2025, 2025)]:
            spec = dict(self.spec, start_year=start, end_year=end)
            days = rotation_dates.sessions(spec)
            first = days.index(rotation_dates.entry(spec))
            calendar = xnys(date(start-2, 1, 1), date(end, 12, 31))
            scored = calendar.sessions_in_range(date(start, 1, 1), date(end, 12, 31))
            self.assertEqual(days[first:], [t.date().isoformat() for t in scored])
            self.assertGreaterEqual(first, 253)
            panel = fixture(days)
            panel["QQQ"] = panel["BIL"]
            orders = rotation_rules.build(panel, spec)
            self.assertEqual(len(orders["monthly"]), 12*(end-start+1))
            if start == 2013:
                rotation_audit.schedules(panel, spec, orders, days[first])
                rows = rotation_account.ledger(panel, orders["strategy"], 5, spec=spec)
                self.assertEqual([r["date"] for r in rows], days[first:])
                with self.assertRaises(ValueError):
                    rotation_audit.schedules(panel, dict(spec, end_year=2014), orders, days[first])

    def test_invalid_window(self):
        for extra in ({"start_year": 2021}, {"end_year": 2021},
                      {"start_year": 2010, "end_year": 2017}, {"start_year": 2024, "end_year": 2026},
                      {"start_year": 2018.0, "end_year": 2020}, {"start_year": 2025, "end_year": 2023}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                rotation_rules.validate(dict(self.spec, **extra))
