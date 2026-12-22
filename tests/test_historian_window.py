import json
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from quantlab import historian as h, historian_daily as daily, historian_window as window
from quantlab import world_database
from quantlab.world_monitor import _seal


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.multiple(h, HOME=self.root, ROOT=self.root))
        self.enterContext(patch.object(daily.resume, "BASE", self.root))
        self.enterContext(patch.object(world_database, "DEFAULT", self.root))
        self.network = self.enterContext(patch.object(h, "transfer", side_effect=AssertionError("Network call")))
        self.day = date(2026, 12, 15)
        self.start = datetime(2026, 12, 15, tzinfo=UTC)
        self.clock = self.enterContext(patch.object(h, "now", return_value=self.start+timedelta(hours=2)))
        self.source = self.root/f"{daily.VINTAGE}.sqlite"
        self.db = h.connection(self.source, create=True)
        self.addCleanup(self.db.close)
        self.save("exchanges", -60, [dict(Code="US")])
        self.save("active US", -50, [dict(Code="A"), dict(Code="B")])
        self.save("eod US A", -40)
        group = ("div US A", "splits US A", "eod US B", "div US B")
        self.save(group[0], 11, group=group)
        self.save(group[1], 12, group=group, index=1)
        self.save("eod US B", 60)

    def save(self, job, seconds, rows=(), *, group=None, index=0):
        timestamp = self.start+timedelta(seconds=seconds)
        raw = json.dumps(rows).encode()
        meta = dict(job=job, status="ok", sha256=h.digest(raw), reserved=timestamp.isoformat(),
                    received=(timestamp+timedelta(seconds=1)).isoformat(),
                    slot=(self.start+timedelta(seconds=10)).isoformat())
        h.save(self.db, job, meta, raw, group=group, index=index)

    def test_counts_receipts_and_restored_reservation_units_separately(self):
        checkpoint = self.root/f"{self.day}.json"
        checkpoint.write_text(json.dumps(dict(vintage=str(daily.VINTAGE), starts=self.start.isoformat(),
                                              ends=(self.start+timedelta(hours=20)).isoformat(),
                                              state="downloading", updated=self.clock.return_value.isoformat(),
                                              requested=8, histories=3, directories=0, deferred={}, refusals=0,
                                              in_flight=["div US B"])))
        status = dict(vintage=str(daily.VINTAGE), finished=(self.clock.return_value-timedelta(seconds=5)).isoformat(),
                      verification="acquiring", database=dict(responses=6, verified=True),
                      last_verified=dict(checked=self.clock.return_value.isoformat(),
                                         prefix=dict(responses=5, sha256="test-prefix")))
        status["verification_digest"] = _seal(status)
        status_path = self.root/"status.json"
        status_path.write_text(json.dumps(status))
        before = self.source.read_bytes()
        result = window.report(self.day, maintenance=window.read_maintenance(status_path))
        self.assertEqual(self.source.read_bytes(), before)
        self.network.assert_not_called()

        self.assertEqual(result["requests"]["local_requested_units"], 8)
        self.assertEqual(result["requests"]["units_linked_to_archived_requests"], 5)
        self.assertEqual(result["requests"]["units_matched_by_restore"], 4)
        self.assertEqual(result["saved"]["history_endpoints"], 3)
        self.assertEqual(result["saved"]["complete_histories"], 1)
        self.assertEqual(result["saved"]["empty_price_endpoints"], 1)
        self.assertEqual(result["saved"]["empty_action_endpoints"], 2)
        self.assertEqual(result["recovery"]["window_imported_receipts"], 3)
        self.assertEqual(result["recovery"]["window_restored_receipts"], 2)
        self.assertEqual(result["recovery"]["pending_restore"], 1)
        self.assertEqual(result["recovery"]["status_age_seconds"], 5)
        self.assertEqual(result["storage"]["change"], {"state": "baseline_missing"})

        status["database"]["verified"] = False
        status_path.write_text(json.dumps(status))
        with self.assertRaisesRegex(ValueError, "checksum"):
            window.read_maintenance(status_path)

    def test_missing_records_and_storage_delta(self):
        earlier = window.report(self.day)
        self.assertEqual(earlier["requests"]["state"], "missing")
        self.assertEqual(earlier["recovery"], {"state": "missing_maintenance"})
        self.assertIsNone(earlier["requests"]["units_matched_by_restore"])
        self.save("div US B", 61)
        self.save("splits US B", 62)
        self.clock.return_value += timedelta(minutes=1)
        later = window.report(self.day, baseline=earlier)
        self.assertEqual(later["saved"]["complete_histories"], 2)
        self.assertEqual(later["storage"]["change"]["state"], "measured")
        self.assertIsNone(later["storage"]["change"]["duckdb_bytes"])
        self.assertEqual(later["storage"]["change"]["sqlite_bytes"],
                         later["storage"]["sqlite_bytes"]-earlier["storage"]["sqlite_bytes"])
        with self.assertRaisesRegex(ValueError, "earlier"):
            window.report(self.day, baseline=later)

    def test_venue_sample_reports_saved_replayed_and_restored_endpoints(self):
        receipts = [(15, "eod LSE VUSA"), (16, "div LSE VUSA"), (17, "splits LSE VUSA"), (18, "eod TO XIU")]
        sample = {v["market"]: v for v in window.venue_sample_status(
            receipts, dict(replay_verified_prefix=17, restored_prefix=15))}
        london = sample["LSE"]
        self.assertEqual((london["expected_endpoints"], london["saved_endpoints"], london["complete_histories"],
                          london["replayed_endpoints"], london["restored_endpoints"]), (9, 3, 1, 3, 1))
        self.assertEqual(sample["TO"]["saved_endpoints"], 1)
        self.assertEqual(sample["TO"]["replayed_endpoints"], 0)
        self.assertIn("div TO XIU", sample["TO"]["missing"])
        self.assertEqual(sample["XETRA"]["saved_endpoints"], 0)
        waiting = window.venue_sample_status([], {})
        self.assertTrue(all(v["replayed_endpoints"] is None and v["restored_endpoints"] is None for v in waiting))

    def test_recovery_from_unfinished_report_has_no_status_timestamp(self):
        in_progress = dict(vintage=str(daily.VINTAGE), verification="acquiring",
                           database=dict(responses=6, verified=True))
        result = window.report(self.day, maintenance=in_progress)["recovery"]
        self.assertIsNone(result["maintenance_finished"])
        self.assertIsNone(result["status_age_seconds"])
        self.assertEqual(result["window_replay_verified_receipts"], 3)
