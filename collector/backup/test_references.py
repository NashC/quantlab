"""Synthetic Mac reference collection, restore and alert checks."""

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import alerts
import backup as b


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(b, "BASE", self.root))
        self.enterContext(patch.object(alerts, "BASE", self.root))
        self.clock = datetime(2026, 12, 14, 23, 40, tzinfo=UTC)
        self.due = b.reference_due(self.clock)
        self.release = "f" * 40
        (self.root / "references.enabled").write_text(self.release)
        items = {k: dict(series=k, last="2026-12-14", rows=233, flags=[], changed=0, removed=0,
                         receipt=ch * 64, observed=self.clock.isoformat()) for k, ch in
                 (("curve", "a"), ("bills", "b"))}
        self.point = dict(snapshot="c" * 64, authority={"x": "y"}, digest="digest", files=3,
                          restored=self.clock.isoformat(), reference_release=self.release,
                          reference_audit=dict(series=items, captures=2))
        self.job = dict(ok=True, snapshot=self.point["snapshot"], checked=self.clock.isoformat())
        self.refresh()

    def refresh(self):
        self.point["research_checksum"] = b.research_checksum(self.point)
        (self.root / "research.json").write_text(json.dumps(self.point))
        self.job["references"] = b.reference_status(self.point, {"failed": []}, self.due)

    def test_dst_weekend_and_late_wake(self):
        for clock, expected in (("2027-01-01T23:35:00Z", "2026-12-31T23:00:00Z"),
                                ("2026-03-09T21:59:00Z", "2026-03-06T23:00:00Z"),
                                ("2026-03-09T22:00:00Z", "2026-03-09T22:00:00Z"),
                                ("2026-11-02T22:59:59Z", "2026-10-30T22:00:00Z")):
            self.assertEqual(b.reference_due(datetime.fromisoformat(clock)), datetime.fromisoformat(expected))

    def test_restored_summary_is_bound_to_verified_research_checkpoint(self):
        self.assertFalse(alerts.reference_issues(self.job, self.clock))
        self.job["references"]["series"]["curve"]["last"] = "2026-12-13"
        self.assertEqual(alerts.reference_issues(self.job, self.clock), {"references"})
        self.refresh()
        self.job["snapshot"] = "d" * 64
        self.assertEqual(alerts.reference_issues(self.job, self.clock), {"references"})

    def test_failures_are_visible_even_after_a_successful_backup(self):
        for result in (None, {"failed": ["bills"]}, {"failed": ["invalid"]}):
            self.job["references"] = b.reference_status(self.point, result, self.due)
            self.assertEqual(alerts.reference_issues(self.job, self.clock), {"references"})
        rows = self.point["reference_audit"]["series"]
        rows["curve"]["flags"] = ["Revised"]
        self.refresh()
        self.assertEqual(alerts.reference_issues(self.job, self.clock), {"reference_review"})
        rows["curve"]["last"] = "2026-12-01"
        self.refresh()
        self.assertEqual(alerts.reference_issues(self.job, self.clock), {"references"})
        del rows["curve"]
        self.refresh()
        self.assertEqual(alerts.reference_issues(self.job, self.clock), {"references"})

    def test_previous_restore_cannot_hide_new_deadline(self):
        later = self.clock + timedelta(days=1)
        self.job["checked"] = later.isoformat()
        self.assertEqual(alerts.reference_issues(self.job, later), {"references"})

    def test_protected_reference_files_and_isolated_commands(self):
        paths = {".quantlab/history/" + item: "hash" for item in ("objects/original", "references/snapshot")}
        self.assertEqual(b.protected_files(paths), paths)
        with self.assertRaises(b.Failure):
            b.protect_history(b.protected_files(paths), {})
        with patch.object(b, "run", return_value=b'{"failed": []}') as run:
            self.assertIsNone(b.reference_job("bad", self.root))
            run.assert_not_called()
            b.reference_job(self.release, self.root)
            argv = run.call_args.args[0]
            self.assertNotIn("--collect-due", argv)
            self.assertEqual(argv[1:], ["-I", "-B", "-m", "quantlab.reference_monitor", str(self.root)])
            b.reference_job(self.release, self.root, self.due)
            self.assertIn("--collect-due", run.call_args.args[0])
            run.side_effect = OSError("sensitive")
            self.assertIsNone(b.reference_job(self.release, self.root))
