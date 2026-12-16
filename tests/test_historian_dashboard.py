import sqlite3
import unittest
from unittest.mock import patch

from quantlab import historian_dashboard as panel


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.current = dict(
            archive=dict(known_history_calls_left=500, responses=7, complete_trios=2),
            queue=dict(requested_daily_cap=300, first_full_utc_day="2027-01-08",
                       exclusive_cutoff="2027-01-10"),
            recovery=dict(imported_prefix=7, replay_verified_prefix=6, restored_prefix=7),
            checked_utc="2026-12-16T12:00:00+00:00",
        )
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE responses(job TEXT PRIMARY KEY, received TEXT)")
        for i, job in enumerate(("exchanges", "eod US A", "div US A", "eod US B", "splits US A",
                                 "splits US B", "div US B")):
            self.db.execute("INSERT INTO responses VALUES (?,?)",
                            (job, f"2026-12-16T{i:02}:00:00+00:00"))
        self.db.execute("PRAGMA query_only=ON")

    def test_restore_credit_requires_replay(self):
        row = panel.coverage(self.db, self.current)
        self.assertEqual(row["trios"], dict(saved=2, imported=2, replayed=1, restored_and_replayed=1))
        self.assertEqual(row["pending_seconds"], 6*3600)
        self.assertEqual(row["awaiting_full_coverage"], 1)
        self.current["recovery"]["replay_verified_prefix"] = 7
        row = panel.coverage(self.db, self.current)
        self.assertEqual(row["trios"]["restored_and_replayed"], 2)
        self.assertIsNone(row["pending_seconds"])

    def test_unknown_is_distinct_from_zero(self):
        self.current["recovery"] = dict(imported_prefix=0)
        row = panel.coverage(self.db, self.current)
        self.assertEqual(row["trios"]["imported"], 0)
        self.assertIsNone(row["trios"]["restored_and_replayed"])
        self.assertEqual(row["pending_seconds"], 12*3600)

    def test_shortfall_counts_zero_days(self):
        result = panel.outlook(self.current, [300, 0, 300])
        self.assertEqual(result["recent"]["calls_left_at_expiry"], 200)
        self.assertEqual(result["cumulative"]["calls_left_at_expiry"], 100)
        self.assertEqual(panel.outlook(self.current, []), {})
        self.assertEqual(panel.outlook(self.current, [0])["recent"]["calls_left_at_expiry"], 500)

    def test_forecast_respects_cap_and_cutoff(self):
        result = panel.outlook(self.current, [999])["recent"]
        self.assertEqual(result["last_utc_day_if_within_policy"], "2027-01-09")
        self.current["queue"]["first_full_utc_day"] = "2027-01-10"
        self.assertEqual(panel.outlook(self.current, [999])["recent"]["calls_left_at_expiry"], 500)

    def test_reject_changed_window(self):
        self.current.update(requests={}, saved=dict(receipts=4))
        with patch.object(panel.window, "report", return_value=self.current), \
                patch.object(panel.window, "read_maintenance"), \
                patch.object(panel.window, "read_json", return_value={}), \
                patch.object(panel.uptime, "report", return_value=dict(saved=5)):
            with self.assertRaisesRegex(ValueError, "Window advanced"):
                panel.dashboard()

    def test_reject_archive_change_even_if_no_new_trio(self):
        self.db.execute("PRAGMA query_only=OFF")
        self.db.execute("INSERT INTO responses VALUES ('eod US C','2026-12-16T07:00:00+00:00')")
        self.db.execute("PRAGMA query_only=ON")
        with self.assertRaisesRegex(ValueError, "Archive advanced"):
            panel.coverage(self.db, self.current)

    def test_inflight_at_close_does_not_change_realized_rate(self):
        self.current.update(window={"phase": "elapsed"}, requests={"in_flight": 300},
                            saved={"receipts": 99, "history_endpoints": 99})
        self.current["queue"]["required_per_day"] = 250
        with patch.object(panel.window, "report", return_value=self.current), \
                patch.object(panel.window, "read_maintenance"), \
                patch.object(panel.window, "read_json", return_value={}), \
                patch.object(panel.forecast, "archive_snapshot"), patch.object(panel, "coverage"), \
                patch.object(panel.resume, "ensure_ready"), patch.object(panel.h, "now") as now, \
                patch.object(panel.pace, "report", return_value={"windows": [{"saved": {"history_endpoints": 21}}]}), \
                patch.object(panel.uptime, "report", return_value=dict(saved=99, saved_per_transfer_hour=None)):
            now.return_value = panel.datetime.fromisoformat("2026-12-16T20:00:01+00:00")
            self.assertEqual(panel.dashboard()["realized"]["recent"]["responses_per_day"], 21)
            self.current["requests"]["in_flight"] = 0
            self.assertEqual(panel.dashboard()["realized"]["recent"]["responses_per_day"], 60)
