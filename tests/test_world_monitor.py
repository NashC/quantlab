import fcntl
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import world_monitor as m


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.clock = datetime(2026, 12, 15, 4, 50, tzinfo=UTC)
        self.enterContext(patch.object(m.h, "now", return_value=self.clock))
        self.enterContext(patch.object(m, "BASE", self.root / "state"))
        self.enterContext(patch.object(m.resume, "BASE", self.root))
        self.data = dict(vintage=m.VINTAGE, starts="2026-12-15T00:00:00+00:00", ends="2026-12-15T20:00:00+00:00",
                         state="quota_stop", requested=9000, updated=self.clock.isoformat(), deferred={},
                         histories=0, directories=2)
        self.checkpoint = self.root / "2026-12-15.json"
        self.checkpoint.write_text(json.dumps(self.data))
        self.db = dict(responses=2, prefix_sha256="b"*64, projection_key="c"*64, caught_up=True, verified=True)
        self.report = dict(database=self.db, acquisition=dict(quiet=True),
                           last_received=(self.clock-timedelta(minutes=12)).isoformat(),
                           backups={name: dict(checked=self.clock.isoformat(), snapshot="a"*64)
                                    for name in ("research", "collector")})
        self.enterContext(patch.object(m.h, "_backup_status", return_value=self.report["backups"]))
        self.audit = self.enterContext(patch.object(m, "reconcile", return_value=dict(
            backup_integrity="PASS", reserved_units_matched=2,
            archives={m.VINTAGE: dict(verified_prefix=m.prefix(self.db))})))

    def test_collection_windows_and_stops(self):
        state, issues = m.acquisition(self.clock)
        self.assertEqual((state["local_headroom"], state["quiet"], issues), (45000, True, []))
        for status, expected in [("provider_stop", ["collection_stopped"]), ("downloading", ["collection_stale"])]:
            self.checkpoint.write_text(json.dumps(dict(self.data, state=status)))
            self.assertEqual(m.acquisition(self.clock+timedelta(hours=2))[1], expected)
        self.assertFalse(m.acquisition(self.clock)[0]["quiet"])
        self.checkpoint.unlink()
        self.assertEqual(m.acquisition(self.clock)[1], ["missing_run"])
        self.assertEqual(m.acquisition(self.clock.replace(hour=0))[1], [])
        self.assertEqual(m.acquisition(self.clock.replace(year=2028))[1], [])
        (self.root / "daily.finished").touch()
        self.assertTrue(m.acquisition(self.clock)[0]["quiet"])

    def test_bad_checkpoint(self):
        for changes in [dict(requested=54001), dict(vintage="2025-12-12"), dict(requested=False)]:
            self.checkpoint.write_text(json.dumps(dict(self.data, **changes)))
            with self.assertRaises(ValueError):
                m.acquisition(self.clock)

    def test_never_audit_an_active_or_unrestored_prefix(self):
        self.report["acquisition"]["quiet"] = False
        self.assertEqual(m.certify(self.report, None), "acquiring")
        self.report["acquisition"]["quiet"] = True
        self.db["caught_up"] = False
        self.assertEqual(m.certify(self.report, None), "acquiring")
        self.db["caught_up"] = True
        self.report["backups"]["collector"]["checked"] = (self.clock-timedelta(hours=1)).isoformat()
        self.assertEqual(m.certify(self.report, None), "awaiting_backup")
        self.audit.assert_not_called()

    def test_reuse_requires_same_projection_and_restored_snapshots(self):
        self.assertEqual(m.certify(self.report, None), "verified")
        prior = self.report["last_verified"]
        self.assertEqual(m.certify(self.report, prior), "previously_verified")
        self.audit.assert_called_once_with(None)
        self.report["backups"]["collector"]["snapshot"] = "e"*64
        self.assertEqual(m.certify(self.report, prior), "verified")
        self.audit.assert_called_with(prior["prefix"])
        self.db["prefix_sha256"] = "c"*64
        with self.assertRaisesRegex(ValueError, "truncated or changed"):
            m.certify(self.report, prior)

    def test_replay_required_and_rollover(self):
        self.db["verified"] = False
        with self.assertRaisesRegex(ValueError, "replay"):
            m.certify(self.report, None)
        self.db["verified"] = True
        with patch.object(m.h, "now", return_value=self.clock.replace(hour=23)):
            self.assertEqual(m.certify(self.report, None), "deferred")
        self.audit.assert_not_called()

    def test_real_incremental_refresh_and_restored_prefix(self):
        source = self.root / (m.VINTAGE + ".sqlite")
        db = m.h.connection(source, create=True)
        self.addCleanup(db.close)
        for i, (job, rows) in enumerate([("exchanges", [dict(Code="US")]), ("active US", [dict(Code="ABC")])]):
            raw = json.dumps(rows).encode()
            stamp = (self.clock-timedelta(minutes=20-i)).isoformat()
            m.h.save(db, job, dict(status="ok", job=job, sha256=m.h.digest(raw), reserved=stamp, received=stamp), raw)
        self.audit.return_value["archives"][m.VINTAGE]["verified_prefix"] = m.h.verify(db)
        with (patch.object(m, "SOURCE", source), patch.object(m, "OUTPUT", self.root / "cache.duckdb"),
              patch.object(m.h, "_backup_status", return_value=self.report["backups"]),
              patch.object(m.world, "room"), patch.object(m.h, "capacity", return_value={"restore_bytes": 0})):
            report = m.run()
            self.assertEqual(report["verification"], "verified", report)
            self.assertEqual(report["acquisition_window"]["saved"], 2, report)
            self.assertEqual(report["acquisition_window"]["pending_restore"], 0)
            self.assertEqual(report["batch_quality"]["state"], "caught_up", report)
            self.assertEqual(report["batch_quality"]["checkpoint"]["projection_key"], report["projection_key"])
            quality = m.BASE / report["batch_quality"]["file"]
            self.assertTrue(quality.is_file())
            self.assertEqual(report["cleaning_preview"]["state"], "baseline", report)
            cleaning = m.BASE / report["cleaning_preview"]["file"]
            initial = cleaning.read_bytes()
            baseline = m.BASE / "venue-coverage-baseline.json.gz"
            self.assertEqual(report["venue_coverage"]["state"], "waiting_for_new_receipts", report)
            self.assertEqual(report["queue"], dict(known_addresses=1, history_endpoints_remaining=3,
                                                    pending_directories=3))
            self.assertFalse(report["research_authorized"])
            (m.BASE / "acquisition-window-2026-12-14.json").write_text("invalid baseline")
            repeated = m.run()
            self.assertEqual(repeated["verification"], "previously_verified")
            window = json.loads((m.BASE / repeated["acquisition_window"]["file"]).read_bytes())
            self.assertEqual(window["storage"]["change"], {"state": "baseline_invalid"})
            self.assertEqual(window["saved"]["receipts"], 2)
            self.assertEqual(repeated["cleaning_preview"]["state"], "reused")
            self.assertEqual(cleaning.read_bytes(), initial)
            self.audit.assert_called_once()
            self.assertEqual(report["replay"], "full")
            self.assertEqual(m.run()["replay"], "unchanged")
            # Changing the saved proof must force a full replay and restore audit.
            path = m.BASE / "status.json"
            edited = json.loads(path.read_text())
            edited["last_verified"]["reserved_units_all_archives"] += 1
            path.write_text(json.dumps(edited))
            self.assertEqual(m.run()["replay"], "full")
            self.assertEqual(self.audit.call_count, 2)
            stamp = (self.clock-timedelta(minutes=8)).isoformat()
            job = "eod US ABC"
            m.h.save(db, job, dict(status="ok", job=job, sha256=m.h.digest(b"[]"), reserved=stamp, received=stamp), b"[]")
            self.audit.return_value["archives"][m.VINTAGE]["verified_prefix"] = m.h.verify(db)
            self.audit.return_value["reserved_units_matched"] = 3
            new = m.run()
            self.assertEqual(new["replay"], "incremental")
            self.assertEqual(new["database"]["replayed_responses"], 1)
            self.assertEqual(new["verification"], "verified")
            self.assertEqual(new["acquisition_window"]["saved"], 3)
            self.assertEqual(new["acquisition_window"]["pending_import"], 0)
            self.audit.assert_called_with(report["last_verified"]["prefix"])
            snapshot = m.world_quality.read_snapshot(quality)["report"]
            self.assertEqual(snapshot["changes"]["counts"], {"newly_started": 1})
            self.assertEqual(new["cleaning_preview"]["state"], "compared")
            self.assertEqual(new["cleaning_preview"]["previous_checkpoint"]["responses"], 2)
            self.assertEqual(new["venue_coverage"]["state"], "no_new_non_us_histories", new)
            self.assertEqual(m.world_quality.read_snapshot(baseline)["report"]["checkpoint"]["responses"], 2)
            quality.write_bytes(quality.read_bytes()[:-4])
            repaired = m.run()
            self.assertEqual(repaired["verification"], "previously_verified")
            self.assertEqual(repaired["batch_quality"]["comparison_reset"], "invalid_snapshot")
            self.assertIsNone(m.world_quality.read_snapshot(quality)["report"]["changes"])

    def test_venue_publication_preserves_the_first_reported_checkpoint(self):
        m.BASE.mkdir(mode=0o700)
        reports = [dict(report_version=2, checkpoint=dict(responses=n), projection_lag_receipts=0)
                   for n in (10, 11, 20)]
        with patch("quantlab.world_venue_coverage.build", side_effect=[
                dict(state="waiting_for_new_receipts"), dict(state="reported"), dict(state="reported")]):
            waiting = m.publish_venue_coverage(reports[0])
            self.assertNotIn("first_file", waiting)
            first = m.publish_venue_coverage(reports[1])
            pinned = m.BASE / first["first_file"]
            original = pinned.read_bytes()
            later = m.publish_venue_coverage(reports[2])
        self.assertEqual(later["first_checkpoint"], reports[1]["checkpoint"])
        self.assertEqual(later["checkpoint"], reports[2]["checkpoint"])
        self.assertEqual(pinned.read_bytes(), original)

    def test_deduplicate_retry_recover_and_preserve_privacy(self):
        with patch.object(m, "notify", side_effect=[OSError, None, None]) as notify, patch.object(
                m, "maintain", side_effect=[ValueError("private details")]*3 + [None, ValueError("again")]):
            self.assertTrue(m.run(alerts=True)["notification_failed"])
            self.assertEqual(m.run(alerts=True)["sent"], ["checkpoint"])
            m.run(alerts=True)
            self.assertEqual(notify.call_count, 2)
            self.assertEqual(m.run(alerts=True)["sent"], [])
            m.run(alerts=True)
            self.assertEqual(notify.call_count, 3)
        status = m.BASE / "status.json"
        self.assertEqual(status.stat().st_mode & 0o077, 0)
        self.assertNotIn("again", status.read_text())
        with (m.BASE / "maintenance.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                m.run()
