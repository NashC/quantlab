from datetime import date
from unittest import TestCase

from quantlab.calendar import xnys
from quantlab.stock_membership_events import membership_events
from quantlab.stock_notices import NOTICES


class MembershipEventsTests(TestCase):
    def test_conflicting_sources(self):
        from unittest.mock import patch
        event = membership_events("2023-01-04")["events"][0]
        with patch("quantlab.stock_membership_events._changes",return_value=[event,dict(event,added=False)]):
            with self.assertRaisesRegex(ValueError,"Conflicting"):
                membership_events("2023-01-04")

    def test_calendar_and_source_inventory(self):
        days = xnys(date(2023, 1, 1), date(2025, 12, 31))
        rows = membership_events("2025-12-31")["events"]
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({(r["effective"], r["symbol"]) for r in rows}), 100)
        extra = [r for r in rows if r["kind"] == "off_cycle"]
        self.assertEqual(len({r["source"] for r in extra}), 20)
        self.assertEqual(sum(r["added"] for r in extra), 23)
        self.assertEqual(sum(not r["added"] for r in extra), 23)
        for r in rows:
            self.assertTrue(days.is_session(r["effective"]))
            self.assertLess(r["announced"], r["effective"])
            self.assertTrue(r["source"].startswith("https://press.spglobal.com/" + r["announced"]))

    def test_separate_release_same_session_and_frozen_cohort(self):
        rows = membership_events("2024-12-23")["events"]
        self.assertEqual({r["symbol"] for r in rows if r["effective"] == "2024-12-23"},
                         {"LII", "CTLT", "APO", "WDAY", "QRVO", "AMTM"})
        self.assertEqual(NOTICES["2024-12-23"]["added"], ["APO", "WDAY"])
        self.assertEqual([r["added"] for r in rows if r["symbol"] == "AMTM"], [True, False])

    def test_spinoff_does_not_advance_deletion(self):
        self.assertFalse(membership_events("2024-03-28", symbol="SOLV")["events"])
        rows = membership_events("2024-04-02")["events"]
        self.assertEqual([r["symbol"] for r in rows[-2:]], ["SOLV", "GEV"])
        self.assertFalse(membership_events("2024-04-02", symbol="XRAY")["events"])
        self.assertFalse(membership_events("2024-04-03", symbol="XRAY")["events"][0]["added"])

    def test_missing_is_unknown_and_future_gaps_hidden(self):
        early = membership_events("2025-06-22", symbol="AAPL")
        self.assertFalse(early["complete"])
        self.assertEqual(early["events"], [])
        self.assertEqual(early["gaps"]["unverified_quarters"], [])
        self.assertEqual(membership_events("2025-06-23")["gaps"]["unverified_quarters"],
                         ["2025-06-23"])
        for day in ("2023-02-29", "2026-01-01", "2022-12-31", "20230402", None):
            with self.assertRaises(ValueError):
                membership_events(day)
