"""Exercise the weekly-to-daily upgrade without credentials or live data."""
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import activate_daily
import collect as c
import test_collect


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_collect.CollectorTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.root = self.fixture.root
        c.collect(self.root)
        (self.root / ".quota.json").unlink()  # Simulate legacy on-disk format.

    def test_migration_keeps_original_bytes_and_is_idempotent(self):
        originals = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(activate_daily.prepare(self.root)["start"], "2026-12-12")
        self.assertEqual(c.read(self.root / ".quota.json")["count"], 6)
        self.fixture.clock += timedelta(days=2)
        self.assertEqual(activate_daily.prepare(self.root)["start"], "2026-12-12")
        self.assertEqual(len(self.fixture.calls), 6)
        self.assertEqual(originals, {p: p.read_bytes() for p in originals})

    def test_prevents_silent_reactivation_on_lost_checkpoint_or_marker(self):
        activate_daily.prepare(self.root)
        marker = self.root / "daily-start.txt"
        marker.unlink()
        (self.root / "days/2026-12-14").mkdir()
        with self.assertRaisesRegex(c.Reject, "Missing activation"):
            activate_daily.prepare(self.root)
        marker.write_bytes(b"2026-12-12\n")
        (self.root / ".quota.json").unlink()
        with self.assertRaisesRegex(c.Reject, "Incomplete existing"):
            activate_daily.prepare(self.root)

    def test_empty_invalid_or_late_state_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(c.Reject):
            activate_daily.prepare(Path(tmp))
        self.fixture.clock = datetime(2026, 12, 14, 23, 15, tzinfo=UTC)
        with self.assertRaisesRegex(c.Reject, "Activate before"):
            activate_daily.prepare(self.root)
        self.assertFalse((self.root / "daily-start.txt").exists())
