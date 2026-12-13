"""Synthetic verified snapshots only. No external programs or notifications."""
import json
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import alerts
import daily_quality as quality
from test_alerts import HEALTHY

HEALTHY = HEALTHY.replace(b"LoadState=", b"NeedDaemonReload=no\nDropInPaths=\nLoadState=")
HEALTHY = HEALTHY.replace(b"Id=quantlab-eodhd.timer", b"Id=quantlab-eodhd.timer\n"
    b"FragmentPath=/etc/systemd/system/quantlab-eodhd.timer\nSubState=waiting\n"
    b"NextElapseUSecRealtime=Sun 2026-12-13 18:05:00 EST").replace(
    b"Id=quantlab-eodhd.service", b"Id=quantlab-eodhd.service\nFragmentPath=/etc/systemd/system/quantlab-eodhd.service")
SOCKET = HEALTHY.split(b"\n\n")[0].replace(b"quantlab-eodhd.timer", b"quantlab-export.socket")
EXPORT = ("\n\nId=" + alerts.EXPORT_INSTANCE + "\nLoadState=loaded\nNeedDaemonReload=no\nDropInPaths="
          "\nFragmentPath=/etc/systemd/system/quantlab-export@.service")
RESOURCES = alerts.RESOURCES + "1000\nyes\n1500000 4096\n1500000 4096\n"
RELEASE = (EXPORT + alerts.SEPARATOR + "".join(f"{digest}  {name}\n"
                                     for name, digest in alerts.release_hashes().items()) + RESOURCES).encode()
BOTH = (HEALTHY + b"\n" + HEALTHY.replace(b"quantlab-eodhd", b"quantlab-eodhd-daily")
        + b"\n" + SOCKET + RELEASE)
MON = "2026-12-14"
TUE = "2026-12-15"
WED = "2026-12-16"


def checkpoint(*completed, start="2026-12-12", review=None, failed=(), incomplete=(), missed=()):
    return dict(history={f"daily-index/{day}.json": "verified" for day in completed},
                daily=dict(start=start, latest=max(completed, default=None),
                           verified=len(completed), review=review or {}, failed=list(failed),
                           incomplete=list(incomplete), missed=list(missed)))


class DailyTests(unittest.TestCase):
    def test_action_gap_is_separate_from_primary(self):
        point = checkpoint(MON)
        point["history"]["actions/start.txt"] = "verified"
        extra = point["daily"]["actions"] = dict(start=MON, completed={}, failed=[], review={}, next_symbol="IEF")
        at = datetime.fromisoformat(MON + "T23:50:00+00:00")
        self.assertEqual(quality.status(point, at - timedelta(seconds=1))["actions"]["missed"], [])
        result = quality.status(point, at)
        self.assertEqual(result["status"], "CLEAR")
        self.assertEqual(alerts.daily_issues(result, {}), {"actions_gap"})
        extra["completed"][MON] = "IEF"
        self.assertFalse(quality.status(point, at)["ok"])
        point["history"][f"actions/{MON}/receipt.json"] = "verified"
        self.assertFalse(quality.status(point, at)["ok"])
        extra["next_symbol"] = "QQQ"
        extra["review"][MON] = ["IEF-div.json"]
        self.assertEqual(alerts.daily_issues(quality.status(point, at), {}), {"actions_review"})
        extra["review"][MON] = ["BIL-eod.json"]
        self.assertFalse(quality.status(point, at)["ok"])
        del point["daily"]["actions"]
        self.assertFalse(quality.status(point, at)["ok"])

    def test_activation_weekend_deadline_dst_and_non_sessions(self):
        for start, deadline in [
                ("2026-12-12", "2026-12-14T23:35:00+00:00"),  # Weekend
                ("2026-11-26", "2026-11-27T23:35:00+00:00"),  # Thanksgiving
                ("2026-07-03", "2026-07-06T22:35:00+00:00"),  # Independence Day observed
                ("2026-03-07", "2026-03-09T22:35:00+00:00")]:
            with self.subTest(start=start):
                empty = checkpoint(start=start)
                at = datetime.fromisoformat(deadline)
                self.assertEqual(quality.status(empty, at - timedelta(seconds=1))["status"], "WAITING")
                result = quality.status(empty, at)
                self.assertEqual(result["status"], "MISSED")
                self.assertEqual(result["expected"], deadline[:10])
                self.assertEqual(result["missed"], [deadline[:10]])

    def test_first_attempt_and_exposure_before_deadline(self):
        early = datetime(2026, 12, 14, 23, 30, tzinfo=UTC)
        for key, expected in (("failed", "FAILED"), ("incomplete", "INCOMPLETE")):
            result = quality.status(checkpoint(**{key: [MON]}), early)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["missed"], [])
        self.assertEqual(quality.status(checkpoint(MON), early)["status"], "CLEAR")

    def test_leading_gap_interior_gap_and_unchanged_snapshot(self):
        now = datetime(2026, 12, 17, 0, tzinfo=UTC)
        saved = checkpoint(TUE, WED)
        result = quality.status(saved, now)
        self.assertEqual(result["status"], "CLEAR")
        self.assertEqual(result["missed"], [MON])
        self.assertEqual(result["verified"], 2)
        stale = quality.status(saved, now + timedelta(days=1))
        self.assertEqual(stale["status"], "MISSED")
        self.assertEqual(stale["missed"], [MON, "2026-12-17"])
        recovered = quality.status(checkpoint(MON, WED, missed=[TUE]), now)
        self.assertEqual(recovered["missed"], [TUE])
        self.assertEqual(recovered["status"], "CLEAR")

    def test_validate_calendar_and_replayed_evidence(self):
        now = datetime(2026, 12, 17, 0, tzinfo=UTC)
        missing = checkpoint(MON)
        missing["history"] = {}
        invalid = [missing, {}, checkpoint("2026-12-12"), checkpoint("2026-12-17"),
                   checkpoint(start="2027-01-01"),
                   checkpoint(MON, failed=[MON]), checkpoint(MON, missed=[MON]),
                   checkpoint(MON, review={TUE: ["SPY-eod.json"]}),
                   checkpoint(MON, review={MON: ["secret"]})]
        for item in invalid:
            result = quality.status(item, now)
            self.assertFalse(result["ok"])
            self.assertNotIn("secret", str(result))
        with patch.object(quality.c, "CALENDAR_SHA256", "invalid"):
            self.assertFalse(quality.status(checkpoint(), now)["ok"])
        self.assertFalse(quality.status(checkpoint(), now.replace(year=2029))["ok"])


class DailyNotificationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in (alerts, alerts.backup):
            self.enterContext(patch.object(module, "BASE", self.root))
        self.run = self.enterContext(patch.object(alerts.backup, "run", return_value=BOTH))
        self.send = self.enterContext(patch.object(alerts, "notify"))
        self.enterContext(patch.object(alerts.time, "time", return_value=1000))

    def check(self, day, evidence, minute=40, *, expected=0):
        now = datetime(2026, 12, day, 23, minute, tzinfo=UTC)
        job = dict(ok=True, through="2026-12-12", checked=now.isoformat(),
                   quality=dict(ok=True, week="2026-12-12", status="CLEAR"))
        if evidence is not None:
            job["daily"] = quality.status(evidence, now)
            job["snapshot"] = "c" * 64
            point = dict(evidence, snapshot=job["snapshot"])
            point["replay_checksum"] = alerts.backup.replay_checksum(point)
            (self.root / "collector.json").write_text(json.dumps(point))
        status = dict(collector=job, research=dict(ok=True, checked=job["checked"]))
        (self.root / "status.json").write_text(json.dumps(status))
        self.assertEqual(alerts.check(now), expected)
        return alerts.report(now)

    def test_supplemental_review_is_not_suppressed_by_primary_on_same_day(self):
        point = checkpoint(MON, review={MON: ["SPY-div.json"]})
        with patch.object(alerts, "pi_issues", return_value=set()):
            self.assertEqual(self.check(14, point), "OK")
            point["history"].update({"actions/start.txt": "verified", f"actions/{MON}/receipt.json": "verified"})
            point["daily"]["actions"] = dict(start=MON, completed={MON: "IEF"}, next_symbol="QQQ",
                                               failed=[], review={MON: ["IEF-div.json"]})
            self.assertEqual(self.check(14, point, 45), "OK")
            self.assertEqual(self.send.call_args.args[1], alerts.MESSAGES["actions_review"])
            self.assertEqual(self.check(14, point, 50), "OK")
            self.assertEqual(self.send.call_count, 2)

    def test_probe_activated_pair_and_detect_lost_monitor(self):
        self.assertEqual(self.check(12, None), "OK")
        self.assertNotIn("daily", self.run.call_args.args[0][-1])
        self.assertEqual(self.check(12, checkpoint()), "OK")
        self.assertIn("quantlab-eodhd-daily.timer", self.run.call_args.args[0][-1])
        self.send.assert_not_called()
        self.run.return_value = HEALTHY + b"\n" + HEALTHY.replace(
            b"quantlab-eodhd", b"quantlab-eodhd-daily").replace(
            b"enabled", b"disabled").replace(b"inactive", b"failed") + b"\n" + SOCKET + RELEASE
        self.assertEqual(alerts.pi_issues(daily=True), {"daily_service", "daily_timer"})
        self.assertEqual(alerts.pi_issues(), set())
        self.run.return_value = HEALTHY
        summary = self.check(12, None)
        for issue in ("daily_quality", "daily_service", "daily_timer"):
            self.assertIn(alerts.MESSAGES[issue], summary)

    def test_pi_drift_and_export_socket_outage(self):
        self.assertFalse(alerts.pi_issues(True))
        for original, changed in [(b"NeedDaemonReload=no", b"NeedDaemonReload=yes"),
                                  (b"DropInPaths=", b"DropInPaths=/override"),
                                  (b"/etc/systemd/system/quantlab-export@.service", b"/wrong/template"),
                                  (b"  /opt/quantlab-collector/daily.py", b"  /wrong/path")]:
            self.run.return_value = BOTH.replace(original, changed, 1)
            self.assertEqual(alerts.pi_issues(True), {"deployment"})
        self.run.return_value = BOTH.replace(SOCKET, SOCKET.replace(b"enabled", b"disabled"))
        self.assertEqual(alerts.pi_issues(True), {"export"})

    def test_idle_timer_must_have_a_next_trigger_and_active_trigger_is_healthy(self):
        self.run.return_value = BOTH.replace(b"SubState=waiting", b"SubState=elapsed")
        self.assertEqual(alerts.pi_issues(True), {"timer", "daily_timer"})
        self.run.return_value = BOTH.replace(b"Sun 2026-12-13 18:05:00 EST", b"")
        self.assertEqual(alerts.pi_issues(True), {"timer", "daily_timer"})
        self.run.return_value = self.run.return_value.replace(b"SubState=waiting", b"SubState=running")
        self.assertFalse(alerts.pi_issues(True))

    def test_clock_and_disk_in_same_read_only_probe(self):
        self.run.return_value = BOTH.replace(b"1500000 4096", b"100 4096", 1).replace(b"\nyes\n", b"\nno\n")
        self.assertEqual(alerts.pi_issues(True), {"pi_space", "pi_clock"})
        self.assertEqual(alerts.resource_issues("939\nyes\n1310720 4096\n1310720 4096", 1000, 1002),
                         {"pi_clock"})
        self.assertEqual(alerts.resource_issues("1001\nyes\n1310720 4096\n1310719 4096", 1000, 1002),
                         {"pi_space"})

    def test_pending_does_not_clear_or_rearm_an_active_miss(self):
        self.assertIn("unconfirmed", self.check(14, checkpoint()))
        now = datetime(2026, 12, 14, 23, 41, tzinfo=UTC)
        path = self.root / "status.json"
        path.write_text(json.dumps(dict(collector=dict(pending=True), research=dict(pending=True))))
        os.utime(path, (now.timestamp(),) * 2)
        alerts.check(now)
        self.assertIn("unconfirmed", alerts.report(now))
        self.assertIn("unconfirmed", self.check(14, checkpoint(), 45))
        self.send.assert_called_once()
        self.assertEqual(self.check(14, checkpoint(MON), 50), "OK")

    def test_daily_summary_must_match_verified_checkpoint_and_export_time(self):
        self.check(14, checkpoint())
        now = datetime(2026, 12, 14, 23, 42, tzinfo=UTC)
        path = self.root / "status.json"
        data = json.loads(path.read_bytes())
        job = data["collector"]
        job["daily"]["status"] = "CLEAR"
        path.write_text(json.dumps(data))
        self.assertEqual(alerts.backup_issues(now), {"daily_quality"})
        early = now.replace(minute=34)
        job.update(export_at=early.isoformat(), daily=quality.status(checkpoint(), early))
        path.write_text(json.dumps(data))
        self.assertEqual(alerts.backup_issues(now), set())
        job["snapshot"] = "b" * 64
        path.write_text(json.dumps(data))
        self.assertEqual(alerts.backup_issues(now), {"daily_quality"})

    def test_backup_failure_does_not_clear_miss_or_disable_deployment_probe(self):
        self.check(14, checkpoint())
        now = datetime(2026, 12, 14, 23, 42, tzinfo=UTC)
        path = self.root / "status.json"
        data = json.loads(path.read_bytes())
        data["collector"] = dict(ok=False, checked=now.isoformat())
        path.write_text(json.dumps(data))
        alerts.check(now)
        self.assertIn(alerts.MESSAGES["daily_missed"], alerts.report(now))
        self.assertEqual(self.send.call_args.args[1], alerts.MESSAGES["collector"])
        (self.root / "alerts.json").unlink()
        alerts.check(now)
        self.assertIn("quantlab-eodhd-daily.timer", self.run.call_args.args[0][-1])

    def test_active_miss_failure_and_recovery(self):
        self.assertIn("unconfirmed", self.check(14, checkpoint()))
        self.assertIn("unconfirmed", self.check(14, checkpoint(), 50))
        self.send.assert_called_once()
        self.assertIn("failed", self.check(15, checkpoint(failed=[TUE])))
        self.assertEqual(self.check(16, checkpoint(WED, failed=[TUE])), "OK")
        self.assertEqual(self.send.call_count, 2)
        self.assertIn("interrupted", self.check(17, checkpoint(WED, failed=[TUE],
                                                              incomplete=["2026-12-17"])))

    def test_new_active_miss_before_reminder_and_failed_delivery(self):
        self.send.side_effect = alerts.backup.Failure("private")
        self.assertIn("submission failed", self.check(14, checkpoint(), 50, expected=1))
        self.send.side_effect = None
        self.assertIn("unconfirmed", self.check(14, checkpoint(), 55))
        self.assertIn("unconfirmed", self.check(15, checkpoint()))
        self.assertEqual(self.send.call_count, 3)

    def test_catch_up_after_sleep_batch_review_and_gap_once(self):
        flags = {TUE: ["GLD-eod.json"]}
        evidence = checkpoint(TUE, WED, review=flags)
        self.send.side_effect = alerts.backup.Failure("private")
        failed = self.check(16, evidence, expected=1)
        self.assertIn("submission failed", failed)
        self.assertNotIn("private", failed)
        self.send.side_effect = None
        self.assertEqual(self.check(16, evidence, 45), "OK")
        self.assertEqual(self.send.call_args.args[0], "Data review")
        for issue in ("daily_review", "daily_gap"):
            self.assertIn(alerts.MESSAGES[issue], self.send.call_args.args[1])
        self.assertEqual(self.check(16, evidence, 55), "OK")
        self.assertEqual(self.check(17, checkpoint(TUE, WED, "2026-12-17", review=flags)), "OK")
        self.assertEqual(self.send.call_count, 2)

    def test_new_reviews_and_sanitized_monitor_failure(self):
        flags = {MON: ["BIL-div.json"]}
        self.assertEqual(self.check(14, checkpoint(MON, review=flags), 50), "OK")
        self.assertEqual(self.check(14, checkpoint(MON, review=flags), 55), "OK")
        self.send.assert_called_once()
        flags[TUE] = ["SPY-splits.json"]
        self.assertEqual(self.check(15, checkpoint(MON, TUE, review=flags)), "OK")
        self.assertEqual(self.send.call_count, 2)
        flags[TUE] = ["secret"]
        summary = self.check(15, checkpoint(MON, TUE, review=flags))
        self.assertIn("Daily check unavailable", summary)
        self.assertNotIn("secret", summary)
        self.assertNotIn("secret", str(self.send.call_args))

    def test_late_same_day_success_does_not_repeat_a_previous_gap(self):
        self.assertIn("unconfirmed", self.check(14, checkpoint()))
        self.assertIn("unconfirmed", self.check(15, checkpoint()))
        self.assertEqual(self.check(15, checkpoint(TUE), 45), "OK")
        self.assertEqual(self.send.call_count, 2)

    def test_review_survives_pending_job_without_repeat(self):
        evidence = checkpoint(MON, review={MON: ["SPY-eod.json"]})
        self.assertEqual(self.check(14, evidence), "OK")
        now = datetime(2026, 12, 14, 23, 41, tzinfo=UTC)
        path = self.root / "status.json"
        data = json.loads(path.read_bytes())
        data["collector"] = dict(pending=True)
        path.write_text(json.dumps(data))
        os.utime(path, (now.timestamp(),) * 2)
        alerts.check(now)
        self.assertIn("quantlab-eodhd-daily.timer", self.run.call_args.args[0][-1])
        self.assertEqual(self.check(14, evidence, 45), "OK")
        self.send.assert_called_once()
