"""No real notifications, SSH, Keychain or research data."""
import json
import os
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import alerts as a

HEALTHY = b"""Id=quantlab-eodhd.timer
ActiveState=active
LoadState=loaded
Result=success
UnitFileState=enabled

Id=quantlab-eodhd.service
ActiveState=inactive
LoadState=loaded
Result=success
UnitFileState=static
"""


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in (a, a.backup):
            self.enterContext(patch.object(module, "BASE", self.root))
        self.run = self.enterContext(patch.object(a.backup, "run", return_value=HEALTHY))
        self.send = self.enterContext(patch.object(a, "notify"))
        self.now = datetime(2026, 12, 12, 14, 40, tzinfo=UTC)
        self.status = self.root / "status.json"
        self.data = dict(collector=dict(ok=True, through="2026-12-12", checked=self.now.isoformat()),
                         research=dict(ok=True, checked=self.now.isoformat()))
        self.data["collector"]["quality"] = dict(ok=True, week="2026-12-12", status="CLEAR")
        self.save()

    def test_quality_notice_and_escalation(self):
        result = self.data["collector"]["quality"]
        result.update(status="REVIEW", incident="one")
        self.save()
        a.check(self.now)
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(a.report(self.now), "OK")
        self.data["collector"]["checked"] = self.data["research"]["checked"] = (self.now + timedelta(days=2)).isoformat()
        self.save()
        later = self.now + timedelta(days=2)
        a.check(later)
        self.assertEqual(self.send.call_count, 1)
        result.update(incident="two")
        self.save()
        a.check(later)
        self.assertEqual(self.send.call_count, 2)
        result.update(status="INVESTIGATE")
        self.save()
        a.check(later)
        self.assertIn("discrepancy", a.report(later))
        result.update(incident="three")
        self.save()
        a.check(later)
        self.assertEqual(self.send.call_count, 4)
        result.update(ok=False)
        self.save()
        a.check(later)
        self.assertIn("quality check unavailable", a.report(later))

    def test_bad_quality_state_and_failed_delivery(self):
        job = self.data["collector"]
        job["quality"].update(status="REVIEW", incident="x")
        self.save()
        self.send.side_effect = a.backup.Failure("private")
        self.assertEqual(a.check(self.now), 1)
        self.assertIn("submission failed", a.report(self.now))
        self.send.side_effect = None
        self.assertEqual(a.check(self.now), 0)
        self.assertEqual(self.send.call_count, 2)
        job["quality"]["week"] = "2026-12-05"
        self.save()
        self.assertEqual(a.backup_issues(self.now), {"quality"})
        del job["quality"]
        self.save()
        self.assertEqual(a.backup_issues(self.now), {"quality"})

    def save(self):
        self.status.write_text(json.dumps(self.data))

    def test_normal_oneshot_and_backup_warnings_are_quiet(self):
        self.data["research"]["warning"] = "low disk space"
        self.save()
        self.assertEqual(a.check(self.now), 0)
        self.send.assert_not_called()
        self.assertEqual(a.report(self.now), "OK")
        self.assertIn("StrictHostKeyChecking=yes", " ".join(self.run.call_args.args[0]))
        self.assertIn("systemctl show", self.run.call_args.args[0][-1])

    def test_installed_market_job_exit_status_and_page_freshness(self):
        with patch.object(a, "BASE", self.root / "Backup"), patch.object(a.backup, "HOME", self.root):
            self.assertFalse(a.market_issues(self.now))
            tools = self.root / "MarketTools/market"
            tools.mkdir(parents=True)
            (tools / "refresh.py").touch()
            pages = self.root / "Market"
            pages.mkdir()
            (pages / "DEVELOPMENT").touch()
            self.run.return_value = b"last exit code = 0"
            for page in ("health.html", "dashboard.html"):
                self.assertEqual(a.market_issues(self.now), {"market"})
                (pages / page).write_text("snapshot")
                os.utime(pages / page, (self.now.timestamp(),) * 2)
            self.assertFalse(a.market_issues(self.now))
            self.assertEqual(a.market_issues(self.now + timedelta(minutes=101)), {"market"})
            self.run.return_value = b"last exit code = 1"
            self.assertEqual(a.market_issues(self.now), {"market"})
            self.run.side_effect = a.backup.Failure("private")
            self.assertEqual(a.market_issues(self.now), {"market"})
            (tools.parent / "local.quantlab.market.plist").touch()
            self.assertFalse(a.market_issues(self.now))
            installed = self.root / "Library/LaunchAgents"
            installed.mkdir(parents=True)
            (installed / "local.quantlab.market.plist").touch()
            self.assertEqual(a.market_issues(self.now), {"market"})

    def test_wake_retry_is_quiet_on_recovery(self):
        with patch.object(a, "pi_issues", side_effect=[{"pi"}, set()]), \
                patch.object(a, "backup_issues", side_effect=[{"research_late"}, set()]), \
                patch.object(a.time, "sleep") as wait:
            self.assertEqual(a.check(self.now, retry=True), 0)
            wait.assert_called_once_with(30)
        self.send.assert_not_called()

    def test_failed_service_and_disabled_timer(self):
        self.run.return_value = HEALTHY.replace(b"inactive", b"failed").replace(b"enabled", b"disabled")
        self.assertEqual(a.pi_issues(), {"timer", "service"})
        self.run.return_value = HEALTHY.replace(b"Result=success", b"Result=exit-code")
        self.assertEqual(a.pi_issues(), {"timer", "service"})

    def test_unavailable_checks_are_distinct_from_service_failure(self):
        self.run.side_effect = subprocess.TimeoutExpired("secret", 3)
        self.assertEqual(a.pi_issues(), {"pi"})
        self.assertEqual(a.backup_issues(self.now), {"agent"})
        self.run.side_effect = None
        self.run.return_value = b"malformed"
        self.assertEqual(a.pi_issues(), {"pi"})

    def test_saturday_grace_in_winter_and_summer(self):
        for month, day, hour in [(12, 12, 14), (7, 11, 13)]:
            due = datetime(2026, month, day, hour, 30, tzinfo=UTC)
            self.assertEqual(a.expected_week(due), due.date())
            self.assertEqual(a.expected_week(due - timedelta(seconds=1)), due.date() - timedelta(days=7))
        self.data["collector"]["through"] = "2026-12-05"
        self.data["collector"]["quality"]["week"] = "2026-12-05"
        self.save()
        self.assertEqual(a.backup_issues(self.now), {"week"})

    def test_overdue_and_backup_failure_are_independent(self):
        self.data["collector"]["overdue"] = True
        self.data["research"].update(ok=False, error="private details")
        self.save()
        self.assertEqual(a.backup_issues(self.now), {"week", "research"})
        a.check(self.now)
        self.send.assert_called_once()
        self.assertNotIn("private", str(self.send.call_args))
        self.assertNotIn("private", a.report(self.now))

    def test_pending_stuck_missing_and_invalid_status(self):
        self.data["research"] = {"pending": True, "ok": False}
        self.save()
        os.utime(self.status, (self.now.timestamp(),) * 2)
        self.assertFalse(a.backup_issues(self.now))
        self.assertEqual(a.backup_issues(self.now + timedelta(minutes=46)), {"research_late"})
        self.status.write_text("[]")
        self.assertEqual(a.backup_issues(self.now), {"status"})
        self.status.unlink()
        self.assertEqual(a.backup_issues(self.now), {"status"})

    def test_stale_and_invalid_timestamps(self):
        self.assertEqual(a.backup_issues(self.now + timedelta(minutes=101)),
                         {"collector_late", "research_late"})
        self.data["collector"]["checked"] = "2026-12-12"
        self.data["research"].update(ok=False)
        self.save()
        self.assertEqual(a.backup_issues(self.now), {"status", "research"})

    def test_batch_new_incidents_rearm_and_remind(self):
        with patch.object(a, "backup_issues", return_value={"collector", "research"}) as jobs:
            a.check(self.now)
            a.check(self.now + timedelta(minutes=30))
            self.send.assert_called_once()
            self.assertIn(a.MESSAGES["collector"], self.send.call_args.args[1])
            self.assertIn(a.MESSAGES["research"], self.send.call_args.args[1])
            jobs.return_value = {"collector"}
            a.check(self.now + timedelta(hours=1))
            self.send.assert_called_once()
            jobs.return_value = {"collector", "research"}
            a.check(self.now + timedelta(hours=2))
            self.assertEqual(self.send.call_args.args[1], a.MESSAGES["research"])
            a.check(self.now + timedelta(hours=24))
            self.assertEqual(self.send.call_args.args[1], a.MESSAGES["collector"])
            self.assertEqual(self.send.call_count, 3)

    def test_submission_failure_is_visible_and_retried(self):
        self.data["collector"]["ok"] = False
        self.save()
        self.send.side_effect = a.backup.Failure("private")
        self.assertEqual(a.check(self.now), 1)
        self.assertIn("submission failed", a.report(self.now))
        self.send.side_effect = None
        self.assertEqual(a.check(self.now), 0)
        self.assertEqual(self.send.call_count, 2)
        self.assertNotIn("submission failed", a.report(self.now))

    def test_report_exit_status_for_daily_check(self):
        with patch.object(a.sys, "argv", ["alerts", "--report"]), \
                patch("builtins.print"), patch.object(a.os, "umask"), \
                patch.object(a, "report", side_effect=["OK", a.MESSAGES["service"]]):
            self.assertEqual(a.main(), 0)
            self.assertEqual(a.main(), 1)
        self.run.assert_not_called()
        self.send.assert_not_called()

    def test_watchdog_rejects_stale_or_untrusted_output(self):
        self.assertIn("unavailable", a.report(self.now))
        a.check(self.now)
        self.assertIn("stale", a.report(self.now + timedelta(minutes=76)))
        (self.root / "alerts.json").write_text(json.dumps(dict(
            issues=["private"], checked=self.now.isoformat(), sent={})))
        self.assertIn("unavailable", a.report(self.now))
        self.assertNotIn("private", a.report(self.now))
