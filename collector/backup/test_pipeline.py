"""Verify the daily backup-to-alert handoff on the Mac without using live services."""
import io
import json
import sys
import shlex
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import alerts
import backup as b


@unittest.skipUnless(sys.platform == "linux" and shutil.which("flock"), "Pi export tools")
class ExportUnitTests(unittest.TestCase):
    def test_exact_export_command_with_isolated_state(self):
        import test_daily_backup as fixture
        import daily_quality
        data = fixture.DailyBackupTests()
        self.addCleanup(data.doCleanups)
        data.setUp()
        data.activate_actions()
        fixture.daily.run(data.root)
        data.advance(240)
        fixture.actions.run(data.root)
        unit = Path(__file__).with_name("quantlab-export@.service").read_text()
        command = next(line.removeprefix("ExecStart=") for line in unit.splitlines()
                       if line.startswith("ExecStart="))
        # Use only the synthetic directory for the lock, deployment and state.
        for source in ("/var/lib/quantlab-eodhd", "/opt/quantlab-collector", "/etc/systemd/system"):
            command = command.replace(source, str(data.root))
        args = shlex.split(command)
        self.assertEqual(args[:3], ["/usr/bin/flock", "--shared", "--nonblock"])
        raw = subprocess.check_output(args)
        self.assertNotIn(data.secret, raw)
        replay = {}
        history, _ = b.inspect_export(raw, data.work / "verified", daily=replay)
        self.assertEqual(replay["verified"], 1)
        self.assertEqual(replay["actions"]["completed"], {"2026-01-05": "IEF"})
        self.assertEqual(replay["latest"], "2026-01-05")
        summary = daily_quality.status(dict(daily=replay, history=history))
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["verified"], 1)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(b, "BASE", self.base))
        self.enterContext(patch.object(alerts, "BASE", self.base))
        self.enterContext(patch.object(b, "run", return_value=b""))
        self.enterContext(patch.object(b, "restic", return_value=b""))
        self.enterContext(patch.object(b.shutil, "disk_usage")).return_value.free = 10 * b.GIB
        self.enterContext(patch.object(sys, "argv", ["backup"]))
        self.enterContext(patch.object(alerts, "pi_issues", return_value=set()))
        self.notify = self.enterContext(patch.object(alerts, "notify"))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(b, "quality_status", return_value=dict(
            ok=True, week="2026-12-12", status="CLEAR")))
        self.enterContext(patch.object(b, "research", return_value=dict(
            files=3, snapshot="b" * 64, digest="research", authority={"x": "y"}, restored=b.stamp())))
        self.daily = dict(start="2026-12-12", latest=None, verified=0, review={},
                          failed=[], incomplete=[], missed=[])
        self.result = dict(snapshot="a" * 64, digest="weekly", restored=b.stamp(),
                           daily=self.daily, through="2026-12-12", history={"daily-start.txt": "hash"})
        self.enterContext(patch.object(b, "collector", return_value=self.result))

    def run_at(self, stamp):
        now = datetime.fromisoformat(stamp).astimezone(UTC)
        self.result["replay_checksum"] = b.replay_checksum(self.result)
        with patch.object(b, "datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            self.assertEqual(b.main(), 0)
        self.assertEqual(alerts.check(now), 0)
        status = json.loads((self.base / "status.json").read_bytes())["collector"]
        self.assertTrue(status["ok"])
        return status["daily"], alerts.report(now)

    def test_same_snapshot_can_go_overdue_and_recover(self):
        info, report = self.run_at("2026-12-12T23:40:00Z")
        self.assertEqual((info["status"], report), ("WAITING", "OK"))
        self.notify.assert_not_called()
        info, report = self.run_at("2026-12-14T23:40:00Z")
        self.assertEqual(info["status"], "MISSED")
        self.assertIn(alerts.MESSAGES["daily_missed"], report)
        self.notify.assert_called_once()
        self.result["history"]["daily-index/2026-12-15.json"] = "hash"
        self.daily.update(verified=1, latest="2026-12-15", missed=["2026-12-14"])
        info, report = self.run_at("2026-12-15T23:40:00Z")
        self.assertEqual((info["status"], report), ("CLEAR", "OK"))
        self.assertEqual(info["missed"], ["2026-12-14"])
        self.notify.assert_called_once()

    def test_analyzer_fault_is_visible_and_does_not_fail_backup(self):
        self.daily["verified"] = 100
        info, report = self.run_at("2026-12-12T23:40:00Z")
        self.assertFalse(info["ok"])
        self.assertIn(alerts.MESSAGES["daily_quality"], report)
