import json
import os
import tempfile
import stat
import unittest
from contextlib import redirect_stdout
from io import StringIO
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import collect as c


class CollectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(redirect_stdout(StringIO()))
        self.clock = datetime(2026, 12, 12, 15, tzinfo=UTC)
        self.secret = b"fakevalue"
        self.calls = []
        self.enterContext(patch.object(c, "now", side_effect=lambda: self.clock))
        self.enterContext(patch.object(c, "token", return_value=self.secret))
        self.enterContext(patch.object(c, "request", side_effect=self.reply))

        def advance(seconds):
            self.clock += timedelta(seconds=seconds)

        self.enterContext(patch.object(c.time, "sleep", side_effect=advance))
        self.enterContext(patch.object(c.shutil, "disk_usage")).return_value.free = 10**10

    def reply(self, symbol, endpoint, first, last, key):
        self.calls.append((symbol, endpoint))
        dates = c.sessions(self.clock.date(), c.window(self.clock)[0].date())
        rows = []
        if endpoint == "eod":
            rows = [dict(date=d, low=1, high=3, open=2, close=2, volume=10,
                         adjusted_close=2) for d in dates]
        if endpoint == "div":
            rows = [dict(date="2026-10-01", currency="USD", unadjustedValue=0.1)]
        return 200, None, json.dumps(rows).encode()

    def test_systemd_credential_permissions(self):
        for mode, group, allowed in [(0o440, 0, True), (0o400, 0, True),
                                     (0o440, 100, False), (0o444, 0, False)]:
            meta = os.stat_result((stat.S_IFREG | mode, 0, 0, 1, 0, group, 0, 0, 0, 0))
            self.assertEqual(c.private_credential(meta), allowed)

    def test_complete_idempotent_and_gap(self):
        self.assertEqual(c.collect(self.root), "collected")
        self.assertEqual(c.collect(self.root), "already collected")
        self.assertEqual(len(self.calls), 6)
        week = self.root / "weeks/2026-12-12"
        receipt = c.read(week / "receipt.json")
        self.assertEqual(receipt["sessions"][-1], "2026-12-11")
        for name, meta in receipt["files"].items():
            self.assertEqual(meta["sha256"], c.sha((week/name).read_bytes()))
        self.clock += timedelta(days=14)
        self.assertEqual(c.collect(self.root), "collected")
        self.assertTrue((self.root/"weeks/2026-12-19/missed.json").is_file())
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.secret, path.read_bytes())

    def test_holiday_and_window(self):
        sat, end = c.window(datetime(2026, 12, 26, 20, tzinfo=UTC))
        self.assertEqual(c.sessions(sat.date(), sat.date())[-1], "2026-12-24")
        self.assertEqual((sat.hour, end.hour), (8, 18))
        self.clock = end.astimezone(UTC) + timedelta(minutes=1)
        with self.assertRaisesRegex(c.Reject, "missed"):
            c.collect(self.root)
        self.assertFalse(self.calls)

    def test_failed_and_interrupted_batches_are_visible(self):
        with patch.object(c, "request", return_value=(403, None, b"")) as request:
            with self.assertRaisesRegex(c.Reject, "403"):
                c.collect(self.root)
            self.assertEqual(request.call_count, 1)
        folder = self.root/"weeks/2026-12-12"
        self.assertTrue((folder/"failure.json").exists())
        self.assertFalse((folder/"receipt.json").exists())
        with self.assertRaisesRegex(c.Reject, "Incomplete"):
            c.collect(self.root)
        self.clock += timedelta(days=2)
        with self.assertRaisesRegex(c.Reject, "missed"):
            c.collect(self.root)
        self.assertTrue((folder/"missed.json").exists())

    def test_corrupt_overlap_blocks_next_receipt(self):
        c.collect(self.root)
        (self.root/"weeks/2026-12-12/SPY-eod.json").write_bytes(b"[]")
        self.clock += timedelta(days=7)
        with self.assertRaisesRegex(c.Reject, "checksum"):
            c.collect(self.root)

    def test_backoff_and_quota(self):
        with patch.object(c, "request", return_value=(429, "30", b"")) as request:
            with self.assertRaisesRegex(c.Reject, "429"):
                c.collect(self.root)
            self.assertEqual(request.call_count, 3)
            c.time.sleep.assert_any_call(30)
        for _ in range(9):
            c.reserve(self.root)
        with self.assertRaisesRegex(c.Reject, "quota"):
            c.reserve(self.root)

    def test_revisions_and_split_units(self):
        before = {"a": (2, 2), "b": (2, 2)}
        self.assertEqual(c.changes(before, {"a": (2, 3), "b": (2, 3)}, "eod"), [])
        self.assertEqual(c.changes(before, {"a": (2, 2), "b": (2, 3)}, "eod"), ["b"])
        day = "2026-01-05"
        split = dict(date=day, split="1/2")
        self.assertEqual(c.normalize(json.dumps([split]), "splits", [day], day)[day], 0.5)
        with self.assertRaises(c.Reject):
            c.normalize(json.dumps([split, split]), "splits", [day], day)
        with self.assertRaises(c.Reject):
            c.normalize("[]", "eod", [day], day)

    def test_volume_revision_across_a_missed_week_survives_restore(self):
        self.assertEqual(c.collect(self.root), "collected")
        first = self.root / "weeks/2026-12-12"
        original = (first / "SPY-eod.json").read_bytes()
        self.clock += timedelta(days=14)

        def revised(symbol, kind, *args):
            status, retry, body = self.reply(symbol, kind, *args)
            if symbol == "SPY" and kind == "eod":
                rows = json.loads(body)
                for row in rows:
                    row["adjusted_close"] *= 2  # Uniform rebase is immaterial.
                    if row["date"] in ("2026-12-10", "2026-12-11"):
                        row["volume"] += 1
                body = json.dumps(rows).encode()
            return status, retry, body

        with patch.object(c, "request", side_effect=revised):
            self.assertEqual(c.collect(self.root), "review")
        self.assertEqual((first / "SPY-eod.json").read_bytes(), original)
        with tempfile.TemporaryDirectory() as tmp:
            root = c.shutil.copytree(self.root, Path(tmp) / "restored")
            self.assertTrue((root / "weeks/2026-12-19/missed.json").is_file())
            path = root / "weeks/2026-12-26/receipt.json"
            receipt = c.read(path)
            self.assertEqual(receipt["previous"], first.name)
            self.assertEqual(receipt["flags"], ["SPY-eod.json"])
            item = receipt["files"]["SPY-eod.json"]
            self.assertEqual(item["revised"], ["2026-12-10", "2026-12-11"])
            with patch.object(c, "request", side_effect=AssertionError):
                self.assertIn("2026-12-26 (review)", c.collect(root, audit=True))
                item["revised"] = []
                path.write_text(json.dumps(receipt))
                with self.assertRaisesRegex(c.Reject, "Revision mismatch"):
                    c.collect(root, audit=True)

    def test_restored_export_with_missing_last_call_fails_before_use(self):
        c.collect(self.root)
        with tempfile.TemporaryDirectory() as tmp:
            # Exports contain the immutable calls and weeks, without the Pi's local marker.
            restored = Path(tmp)
            for folder in ("calls", "weeks"):
                c.shutil.copytree(self.root / folder, restored / folder)
            self.assertIn("verified archive", c.collect(restored, audit=True))
            self.assertFalse((restored / ".lock").exists())
            self.assertFalse((restored / ".quota.json").exists())
            (restored / "calls/2026-12-12-05").unlink()
            with self.assertRaisesRegex(c.Reject, "quota history"):
                c.collect(restored, audit=True)
            with self.assertRaisesRegex(c.Reject, "quota history"):
                c.reserve(restored)
        self.assertEqual(len(self.calls), 6)

    def test_audit_detects_damaged_current_batch_without_fetching(self):
        c.collect(self.root)
        folder = self.root / "weeks/2026-12-12"
        self.clock += timedelta(hours=32)
        for name in ("receipt.json", "BIL-splits.json", "SPY-div.json"):
            with self.subTest(name=name):
                path = folder / name
                original = path.read_bytes()
                path.write_bytes(b"{")
                with self.assertRaises(c.Reject):
                    c.collect(self.root)
                path.write_bytes(original)
        self.assertEqual(len(self.calls), 6)

    def test_corrupt_prior_is_detected_before_spending_quota(self):
        c.collect(self.root)
        (self.root / "weeks/2026-12-12/BIL-splits.json").write_bytes(b"bad")
        self.clock += timedelta(days=7)
        with self.assertRaisesRegex(c.Reject, "checksum"):
            c.collect(self.root)
        self.assertEqual(len(self.calls), 6)
        self.assertFalse((self.root / "weeks/2026-12-19/started.json").exists())

    def test_wrong_week_missing_endpoint_and_bad_metadata(self):
        c.collect(self.root)
        folder = self.root / "weeks/2026-12-12"
        path = folder / "receipt.json"
        original = path.read_bytes()
        for key, value in [("today", "2026-12-19"), ("files", {}), ("sessions", []),
                           ("completed", "2026-12-14T00:00:00+00:00"), ("previous", "2026-12-05")]:
            with self.subTest(key=key):
                receipt = json.loads(original)
                receipt[key] = value
                path.write_text(json.dumps(receipt))
                with self.assertRaises(c.Reject):
                    c.collect(self.root)
        path.write_bytes(original)
        (folder / "missed.json").write_text("{}")
        with self.assertRaises(c.Reject):
            c.collect(self.root)

    def test_atomic_create_on_sync_failure_and_collision(self):
        path = self.root / "receipt.json"
        with patch.object(c.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                c.write(path, {"status": "collected"})
        self.assertFalse(path.exists())
        c.write(path, b"original")
        with self.assertRaises(FileExistsError):
            c.write(path, b"replacement")
        self.assertEqual(path.read_bytes(), b"original")

    def test_clock_regression_does_not_mutate_history(self):
        c.collect(self.root)
        self.clock += timedelta(days=14)
        c.collect(self.root)
        self.clock -= timedelta(days=7)
        with self.assertRaisesRegex(c.Reject, "Clock"):
            c.collect(self.root)

    def test_one_bad_calendar_entry(self):
        bad = self.root / "xnys.txt"
        bad.write_text(c.CALENDAR.read_text().replace("2026-07-01\n", ""))
        with patch.object(c, "CALENDAR", bad):
            with self.assertRaisesRegex(c.Reject, "calendar"):
                c.collect(self.root)
        self.assertFalse(self.calls)

    def test_review_is_visible_on_rerun(self):
        def no_distributions(symbol, kind, *args):
            if kind == "div":
                return 200, None, b"[]"
            return self.reply(symbol, kind, *args)

        with patch.object(c, "request", side_effect=no_distributions):
            self.assertEqual(c.collect(self.root), "review")
        self.assertEqual(c.collect(self.root), "already collected (review)")

    def test_offline_audit_reads_restored_history_without_writes(self):
        c.collect(self.root)
        self.clock += timedelta(days=14)
        c.collect(self.root)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "copy"
            c.shutil.copytree(self.root, copy)
            with patch.object(c, "token", side_effect=AssertionError), \
                    patch.object(c, "write", side_effect=AssertionError):
                self.assertIn("verified archive", c.collect(copy, audit=True))
                (copy / "weeks/2026-12-19/missed.json").unlink()
                with self.assertRaisesRegex(c.Reject, "incomplete"):
                    c.collect(copy, audit=True)
            self.assertFalse((copy/"weeks/2026-12-19/missed.json").exists())
            self.assertEqual(len(self.calls), 12)

    def test_long_gap_without_common_dates_requires_review(self):
        revisions = c.changes({"old": (1, 1)}, {"new": (1, 1)}, "eod")
        self.assertIsNone(revisions)
        self.assertTrue(c.needs_review("eod", {"new": (1, 1)}, revisions))

    def test_low_storage_stops_before_reserving_quota(self):
        c.shutil.disk_usage.return_value.free = 1
        with self.assertRaisesRegex(c.Reject, "5 GiB"):
            c.collect(self.root)
        self.assertFalse(self.calls)
        self.assertFalse((self.root/"calls").exists())

    def test_late_response_has_no_receipt(self):
        def late(*args):
            response = self.reply(*args)
            self.clock += timedelta(days=2)
            return response

        with patch.object(c, "request", side_effect=late):
            with self.assertRaisesRegex(c.Reject, "late"):
                c.collect(self.root)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((self.root/"weeks/2026-12-12/receipt.json").exists())


if __name__ == "__main__":
    unittest.main()
