import json
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from quantlab import historian_pace as pace, historian_daily as daily


class PaceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.total = 0

    def save(self, i, n, *, covered=True):
        day = daily.FIRST+timedelta(days=i)
        self.total += n
        report = dict(schema=1, vintage=str(daily.VINTAGE), utc_day=str(day),
                      window=dict(phase="elapsed", starts=f"{day}T00:00:00+00:00", ends=f"{day}T20:00:00+00:00"),
                      checked_utc=f"{day}T21:00:00+00:00",
                      saved=dict(receipts=n, history_endpoints=n, complete_histories=n//3,
                                 directory_receipts=0, history_pace=None, reserved_at_or_after_window_close=0),
                      archive=dict(addresses=100, responses=self.total+5, history_responses=self.total,
                                   complete_trios=self.total//3, catalogue_pending=2,
                                   known_history_calls_left=300-self.total),
                      requests=dict(local_requested_units=n+1, units_linked_to_archived_requests=n+1,
                                    units_matched_by_restore=n+1 if covered else 0, in_flight=0,
                                    checkpoint_saved_receipts=n),
                      storage=dict(change=dict(state="baseline_missing")),
                      recovery=dict(window_imported_receipts=n, window_replay_verified_receipts=n,
                                    window_restored_receipts=n if covered else 0))
        (self.root/f"acquisition-window-{day}.json").write_text(json.dumps(report))
        return day, report

    def test_zero_days_and_partial_group(self):
        self.save(0, 6)
        zero, _ = self.save(1, 0)
        day, _ = self.save(2, 9)
        result = pace.report(self.root, day, expires=day+timedelta(days=3))
        self.assertEqual(result["zero_intake_days"], [str(zero)])
        self.assertEqual(result["model"]["required_per_day"], 143)
        self.assertEqual(result["recent"]["saved_per_window"], 4.5)
        self.assertEqual(result["cumulative"]["saved_per_window"], 5)
        self.assertEqual(result["cumulative"]["projected_shortfall"], 275)
        self.assertEqual(result["windows"][0]["reserved_without_receipts"], 1)
        self.assertFalse(result["two_reconciled_windows_with_restored_histories"])

    def test_late_restore_and_cutoff(self):
        self.save(0, 3, covered=False)
        day, _ = self.save(1, 6)
        result = pace.report(self.root, day, expires=day+timedelta(days=1))
        self.assertIsNone(result["model"]["required_per_day"])
        self.assertEqual(result["cumulative"]["projected_shortfall"], 291)
        self.assertIsNone(result["windows"][0]["restored_complete_histories"])
        self.total = 0
        _, restored = self.save(0, 3)
        self.total = 0
        self.save(0, 3, covered=False)
        with patch.object(pace.window, "report", return_value=restored):
            updated = pace.report(self.root, day, maintenance={"checked": True})
        self.assertTrue(updated["two_reconciled_windows_with_restored_histories"])
        self.assertEqual(updated["windows"][0]["restored_complete_histories"], 1)

    def test_missing_day_is_unknown_and_archive_gap_blocks(self):
        day, _ = self.save(1, 3)
        with self.assertRaises(FileNotFoundError):
            pace.report(self.root, day)
        self.save(0, 3)
        with self.assertRaisesRegex(ValueError, "Archive delta"):
            pace.report(self.root, day)

    def test_oldest_pending_uses_smallest_prefix_and_reservation_day(self):
        day = daily.FIRST
        source = self.root/f"{daily.VINTAGE}.sqlite"
        db = sqlite3.connect(source)
        self.addCleanup(db.close)
        db.execute("CREATE TABLE responses (reserved TEXT, received TEXT)")
        db.executemany("INSERT INTO responses VALUES (?,?)", [
            (f"{day}T01:00:00+00:00", "01"), (f"{day}T02:00:00+00:00", "02"),
            (f"{day+timedelta(days=1)}T00:00:00+00:00", "00")])
        db.commit()
        with patch.object(pace.h, "ROOT", self.root):
            self.assertEqual(pace.oldest_pending(day, {}), "01")
            recovery = dict(imported_prefix=3, replay_verified_prefix=1, restored_prefix=2)
            self.assertEqual(pace.oldest_pending(day, recovery), "02")

    def test_open_window_rejected(self):
        day, report = self.save(0, 3)
        report["window"]["phase"] = "within_window"
        with self.assertRaisesRegex(ValueError, "closed"):
            pace.summarize(report, day)

    def test_only_explicit_unreserved_units_can_explain_unlinked_attempts(self):
        day, report = self.save(0, 3)
        report["requests"]["local_requested_units"] += 5
        self.assertFalse(pace.summarize(report, day)["reconciled"])
        report["requests"]["confirmed_unreserved_units"] = 5
        self.assertTrue(pace.summarize(report, day)["reconciled"])
        report["requests"]["confirmed_unreserved_units"] = -5
        with self.assertRaisesRegex(ValueError, "Invalid unreserved"):
            pace.summarize(report, day)

    def test_do_not_credit_impossible_or_boolean_coverage(self):
        day, report = self.save(0, 1)
        for count in (True, -1, 2):
            report["recovery"]["window_restored_receipts"] = count
            with self.assertRaisesRegex(ValueError, "Invalid replay"):
                pace.summarize(report, day)

    def test_legacy_report_only_imports_unreserved_from_same_checkpoint(self):
        day, report = self.save(0, 3)
        report["requests"].update(state="paused", updated=f"{day}T20:00:00+00:00",
                                  local_requested_units=7)
        (self.root/f"acquisition-window-{day}.json").write_text(json.dumps(report))
        self.assertEqual(pace.report(self.root, day)["windows"][0]["local_minus_accounted_units"], 3)
        report["requests"]["confirmed_unreserved_units"] = 3
        with patch.object(pace.window, "report", return_value=report):
            refreshed = pace.report(self.root, day, maintenance={"checked": True})
            self.assertTrue(refreshed["windows"][0]["reconciled"])
            report["requests"]["updated"] = f"{day}T20:05:00+00:00"
            with self.assertRaisesRegex(ValueError, "checkpoint changed"):
                pace.report(self.root, day, maintenance={"checked": True})
