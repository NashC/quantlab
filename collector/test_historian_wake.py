import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import historian_wake as wake


class WakeTests(unittest.TestCase):
    clock = datetime(2026, 12, 16, 16, 52, tzinfo=UTC)
    waiting = dict(state="waiting", reason_code="backup_wait", phase="readiness",
                   vintage="2026-12-13", requested=9300, ends="2026-12-16T20:00:00+00:00", starts="2026-12-16T00:00:00+00:00",
                   updated="2026-12-16T16:48:42+00:00")

    def test_candidates(self):
        self.assertTrue(wake.candidate(self.waiting, self.clock))
        for changed in [dict(state="provider_stop"), dict(state="stopped"), dict(state="quota_stop"),
                        dict(in_flight=["eod US A"]), dict(requested=54000), dict(phase="audit"),
                        dict(reason_code="disk_reserve"), dict(vintage="2026-12-12")]:
            self.assertFalse(wake.candidate(self.waiting | changed, self.clock))
        for clock in [self.clock.replace(hour=20), self.clock.replace(minute=35),
                      self.clock + timedelta(days=1)]:
            self.assertFalse(wake.candidate(self.waiting, clock))

    def test_only_confirmed_transient_failures(self):
        probe = self.waiting | dict(state="unavailable", phase="probe", reason_code="ssh_timeout")
        self.assertTrue(wake.candidate(probe, self.clock))
        self.assertFalse(wake.candidate(probe, self.clock - timedelta(minutes=2)))
        self.assertFalse(wake.candidate(probe | dict(phase="dispatch"), self.clock))
        free = probe | dict(phase="dispatch", reason_code="usage_lookup_transport")
        self.assertFalse(wake.candidate(free, self.clock))
        self.assertTrue(wake.candidate(free | dict(group_reserved_units=0), self.clock))

    def test_busy_pending_and_dry_checks_never_kick(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(wake, "BASE", Path(tmp)), \
                patch.object(wake.daily.resume, "ensure_ready") as gate, \
                patch.object(wake.subprocess, "run") as run:
            (wake.BASE / "2026-12-16.json").write_text(json.dumps(self.waiting))
            self.enterContext(patch.object(wake, "AGENTS", Path(tmp)))
            self.enterContext(patch.object(wake, "RELEASE", Path(tmp)))
            (wake.BASE / "daily.plist").write_bytes(b"current")
            (wake.BASE / (wake.DAILY + ".plist")).write_bytes(b"current")
            status = self.enterContext(patch.object(wake.subprocess, "check_output"))
            status.return_value = "\n\tstate = running\n"
            self.assertEqual(wake.check(self.clock, True), "busy")
            status.return_value = "\n\tstate = not running\n\tactive count = 0\n"
            gate.side_effect = ValueError("pending")
            self.assertEqual(wake.check(self.clock, True), "gated")
            gate.side_effect = None
            self.assertEqual(wake.check(self.clock), "ready")
            run.assert_not_called()
            self.assertEqual(wake.check(self.clock, True), "requested")
            run.assert_called_once_with(["/bin/launchctl", "kickstart",
                                         f"gui/{wake.os.getuid()}/{wake.DAILY}"], check=True, timeout=10)

    def test_changed_during_preflight(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(wake, "BASE", Path(tmp)), patch.object(
                wake.subprocess, "check_output") as launch:
            path = Path(tmp) / "2026-12-16.json"
            path.write_text(json.dumps(self.waiting))
            with patch.object(wake.daily.resume, "ensure_ready", side_effect=lambda _: path.write_text("{}")):
                self.assertEqual(wake.check(self.clock, True), "changed")
            launch.assert_not_called()

    def test_invalid_timestamp_and_wrong_window(self):
        for change in (dict(updated=None), dict(updated="2026-12-16"), dict(ends="later")):
            self.assertFalse(wake.candidate(self.waiting | change, self.clock))
