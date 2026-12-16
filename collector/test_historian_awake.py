import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import historian_awake as awake


class GuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.base = self.home / "Library/Application Support/QuantLab/HistorianResume"
        self.base.mkdir(parents=True, mode=0o700)
        self.now = datetime(2026, 12, 16, 10, 35, tzinfo=UTC)
        self.path = self.base / "2026-12-16.json"

    def checkpoint(self, **kwargs):
        data = dict(vintage="2026-12-13", starts="2026-12-16T00:00:00+00:00",
                    ends="2026-12-16T20:00:00+00:00", requested=9300, state="waiting")
        self.path.write_text(json.dumps(data | kwargs))

    def test_maintains_across_backup_break_without_touching_checkpoint(self):
        self.assertEqual(awake.eligible(self.now, self.base), "eligible")
        for state in ("waiting", "paused", "awaiting_restore", "downloading"):
            self.checkpoint(state=state)
            before = self.path.read_bytes()
            self.assertEqual(awake.eligible(self.now, self.base), "eligible")
            self.assertEqual(self.path.read_bytes(), before)

    def test_stops_and_invalid_state(self):
        for state in ("quota_stop", "provider_stop", "run_limit", "stopped",
                      "eligible_queue_finished", "unknown"):
            self.checkpoint(state=state)
            self.assertEqual(awake.eligible(self.now, self.base), "terminal_or_unknown")
        for change in (dict(requested=54000), dict(requested=True), dict(vintage="stale")):
            self.checkpoint(**change)
            self.assertNotEqual(awake.eligible(self.now, self.base), "eligible")
        self.checkpoint()
        (self.base / "daily.finished").touch()
        self.assertEqual(awake.eligible(self.now, self.base), "finished")

    def test_boundaries(self):
        for when in (self.now.replace(hour=20), self.now.replace(day=14),
                     datetime(2027, 1, 10, tzinfo=UTC)):
            self.assertEqual(awake.eligible(when, self.base), "outside_term_or_window")

    def test_power_and_job_checks(self):
        with patch.object(awake, "BASE", self.base), patch.object(awake, "datetime") as clock, \
                patch("subprocess.run") as launch, patch("subprocess.check_output") as pmset:
            clock.now.return_value = self.now
            for power in ("Now drawing from 'Battery Power'", "", "Now drawing from 'AC Power'\ndischarging",
                          "Now drawing from 'AC Power'\nDischarging", "Now drawing from 'AC Power' (unknown)"):
                pmset.return_value = power
                self.assertEqual(awake.check()[1], 0)
            launch.assert_not_called()
            pmset.return_value = "Now drawing from 'AC Power'\ncharged"
            launch.return_value.returncode = 1
            self.assertEqual(awake.check(), ("daily_not_loaded", 0))
            launch.return_value.returncode = 0
            self.assertEqual(awake.check(), ("eligible", 33900))
            self.path.write_text("not JSON")
            self.assertEqual(awake.check(), ("readiness_unknown", 0))

    def test_guard_releases_on_change(self):
        with patch.object(awake, "check", side_effect=[("eligible", 90), ("stop", 0)]), \
                patch("subprocess.Popen") as popen:
            proc = popen.return_value.__enter__.return_value
            proc.wait.side_effect = subprocess.TimeoutExpired("caffeinate", 30)
            proc.poll.return_value = None
            self.assertEqual(awake.protect(), 0)
            popen.assert_called_once_with(["/usr/bin/caffeinate", "-s", "-t", "90", "-w", str(os.getpid())])
            proc.terminate.assert_called_once()

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS plutil")
    def test_stage_isolated(self):
        python = self.base.parent / "HistoryTools/bin/python"
        python.parent.mkdir(parents=True)
        python.symlink_to(sys.executable)
        script = Path(__file__).resolve().with_name("install-historian-awake-mac.sh")
        subprocess.run(["/bin/sh", str(script), "--stage"], env=dict(os.environ, HOME=str(self.home)),
                       check=True, capture_output=True)
        config = plistlib.loads((self.base / "awake-v1/awake.plist").read_bytes())
        self.assertEqual(config["Label"], "local.quantlab.historian-awake")
        self.assertEqual(config["ProgramArguments"][-1], "--protect")
        self.assertFalse((self.home / "Library/LaunchAgents").exists())

    def test_release_when_suspended_across_midnight(self):
        with patch.object(awake, "datetime") as clock, patch.object(awake, "check", return_value=("eligible", 60)), \
                patch("subprocess.Popen") as popen:
            clock.now.side_effect = [self.now, self.now.replace(day=17)]
            proc = popen.return_value.__enter__.return_value
            proc.wait.side_effect = subprocess.TimeoutExpired("caffeinate", 30)
            proc.poll.return_value = None
            self.assertEqual(awake.protect(), 0)
            proc.terminate.assert_called_once()
