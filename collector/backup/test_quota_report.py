import hashlib
import unittest
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import backup
import quota_report as report


DAY = date(2026, 12, 14)
NOON = datetime.combine(DAY, datetime.min.time(), UTC) + timedelta(hours=12)
POLICY = dict(tier="historian", starts="2026-12-13", expires="2027-01-10", local_limit=200, max_batch=400)


def checkpoint(slots=184, **kwargs):
    calls = {f"calls/{DAY}-{n:02}": hashlib.sha256(f"slot {n}".encode()).hexdigest()
             for n in range(slots)}
    marker = hashlib.sha256(b"".join(bytes.fromhex(sha) for sha in calls.values())).hexdigest()
    result = dict(history=calls, snapshot="a" * 64, quota=dict(count=slots, digest=marker),
                  subscriptions={str(DAY): [dict(POLICY)]}, restored=NOON.isoformat(), checked_all=NOON.isoformat(),
                  **kwargs)
    result["replay_checksum"] = backup.replay_checksum(result)
    return result


def acquisition():
    return dict(checked_utc=(NOON + timedelta(hours=6)).isoformat(), utc_day=str(DAY),
                vintage=str(report.daily.VINTAGE),
                window=dict(starts="2026-12-14T00:00:00+00:00", ends="2026-12-14T03:28:00+00:00",
                            phase="elapsed"),
                requests=dict(state="quota_stop", local_requested_units=8730, local_request_limit=9000,
                              units_linked_to_archived_requests=8730, units_matched_by_restore=8730, in_flight=0),
                saved=dict(receipts=8730, history_endpoints=8643, directory_receipts=87,
                           complete_histories=2881, reserved_at_or_after_window_close=0),
                recovery=dict(window_replay_verified_receipts=8730, window_restored_receipts=8730,
                              replay_verified_prefix=8784, restored_prefix=8784),
                archive=dict(responses=8784),
                storage=dict(additional_archive_bytes=1024))


class QuotaReportTests(unittest.TestCase):
    def test_reproduces_december_14_and_distinguishes_counts(self):
        result = report.summarize(acquisition(), checkpoint(), None, None, True)
        slots = result["local_reservation_slots"]
        self.assertEqual((slots["reserved_slots"], slots["limit_slots"], slots["scheduled_slots_protected"],
                          slots["available_slots_for_worldwide"]), (184, 200, 16, 0))
        self.assertEqual(result["worldwide_call_units"]["locally_requested"], 8730)
        self.assertEqual(result["responses"]["restored"], 8730)
        self.assertEqual(result["responses"]["restored_prefix_responses"], 8784)
        self.assertEqual(result["provider_calls"]["configured_paid_allowance"], 100000)
        self.assertIsNone(result["provider_calls"]["used_units"])
        self.assertEqual(result["acquisition"]["observed_constraints"], [
            "window_closed", "remaining_local_slots_protected_for_scheduled_jobs"])
        self.assertIn("2026-12-14 19:00 EST", report.display(result))

    def test_manual_receipts_are_separate_from_the_scheduled_workers_counter(self):
        run = acquisition()
        run["saved"].update(receipts=9030, reserved_at_or_after_window_close=300)
        run["requests"]["units_linked_to_archived_requests"] = 9030
        result = report.summarize(run, checkpoint(), None, None, True)
        self.assertEqual(result["worldwide_call_units"]["locally_requested"], 8730)
        self.assertEqual(result["worldwide_call_units"]["archived_reservation_units"], 9030)
        self.assertEqual(result["responses"]["saved_after_scheduled_close"], 300)
        self.assertIn("300 saved responses were requested after the scheduled close", report.display(result))

    def test_releases_capacity_only_for_dated_restored_receipts(self):
        data = checkpoint()
        data["history"][f"days/{DAY}/receipt.json"] = "test"
        data["history"]["actions/2026-12-11/receipt.json"] = "test"
        data["replay_checksum"] = backup.replay_checksum(data)
        slots = report.restored_slots(DAY, data, None, NOON)
        self.assertEqual(slots["scheduled_slots_protected"], 2)
        self.assertEqual(slots["available_slots_for_worldwide"], 14)

    def test_reports_v2_slots_and_legacy_same_day_policy(self):
        data = checkpoint(214)
        data["subscriptions"][str(DAY)].append(dict(POLICY, local_limit=500, policy_version=2))
        data["replay_checksum"] = backup.replay_checksum(data)
        slots = report.restored_slots(DAY, data, None, NOON)
        self.assertEqual((slots["policy_version"], slots["limit_slots"], slots["reserved_slots"],
                          slots["available_slots_for_worldwide"], slots["shared_reserved_units_limit"]),
                         (2, 500, 214, 270, 80000))
        data["subscriptions"][str(DAY)][-1] = dict(POLICY, local_limit=500, policy_version=3)
        data["replay_checksum"] = backup.replay_checksum(data)
        with self.assertRaisesRegex(ValueError, "Unsupported paid quota policy"):
            report.restored_slots(DAY, data, None, NOON)

    def test_unobserved_future_day_does_not_claim_unused_slots(self):
        tomorrow = DAY + timedelta(days=1)
        slots = report.restored_slots(tomorrow, checkpoint(), None, NOON)
        self.assertEqual(slots["limit_slots"], 200)
        self.assertEqual(slots["coverage"], "observation_predates_day")
        self.assertIsNone(slots["reserved_slots"])
        self.assertIsNone(slots["available_slots_for_worldwide"])

    def test_uses_new_successful_confirmation_of_the_same_restore(self):
        data = checkpoint()
        status = {key: data[key] for key in ("snapshot", "restored", "checked_all")}
        status.update(ok=True, checked=(NOON + timedelta(hours=1)).isoformat())
        self.assertEqual(report.restored_slots(DAY, data, status, NOON + timedelta(hours=2))["observed_utc"],
                         status["checked"])
        status["snapshot"] = "wrong"
        self.assertEqual(report.restored_slots(DAY, data, status, NOON + timedelta(hours=2))["observed_utc"],
                         data["restored"])

    def test_provider_observation_requires_exact_day_and_quota_only_fields(self):
        source = dict(observed_utc=NOON.isoformat(), usage_utc_day=str(DAY),
                      included_daily_limit=100000, used_units=99880)
        result = report.summarize(acquisition(), checkpoint(180), None, source, True)
        self.assertEqual(result["provider_calls"]["remaining_included_units"], 120)
        self.assertEqual(result["provider_calls"]["usage_utc_day"], str(DAY))
        self.assertIn("provider_headroom_at_observation", result["acquisition"]["observed_constraints"])
        self.assertRaisesRegex(ValueError, "requested UTC day", report.provider_usage,
                               DAY + timedelta(days=1), NOON, source)
        self.assertRaisesRegex(ValueError, "quota-only", report.provider_usage,
                               DAY, NOON, dict(source, extra_balance=1000))

    def test_preserves_provider_counter_day_across_midnight(self):
        observed = NOON + timedelta(hours=13)
        sample = dict(observed_utc=observed.isoformat(), usage_utc_day=str(DAY),
                      included_daily_limit=100000, used_units=99800)
        report_data = report.provider_usage(DAY, observed, sample)
        self.assertEqual(report_data["usage_utc_day"], str(DAY))
        self.assertEqual(report_data["remaining_included_units"], 200)
        with self.assertRaisesRegex(ValueError, "requested UTC day"):
            report.provider_usage(observed.date(), observed, sample)
        sample["observed_utc"] = NOON.isoformat()
        del sample["usage_utc_day"]
        uncertain = report.provider_usage(DAY, observed, sample)
        self.assertEqual(uncertain["state"], "reporting_day_unconfirmed")
        self.assertIsNone(uncertain["remaining_included_units"])

    def test_an_old_slot_observation_does_not_explain_a_new_stop(self):
        run = acquisition()
        run["requests"]["updated"] = (NOON + timedelta(hours=1)).isoformat()
        result = report.summarize(run, checkpoint(), None, None, True)
        self.assertEqual(result["local_reservation_slots"]["coverage"], "predates_worker_update")
        self.assertIn("recorded_quota_stop_cause_unconfirmed", result["acquisition"]["observed_constraints"])
        self.assertNotIn("remaining_local_slots_protected_for_scheduled_jobs",
                         result["acquisition"]["observed_constraints"])

    def test_independently_counts_live_scope_on_matching_checkpoint(self):
        path = Path(self.enterContext(TemporaryDirectory())).resolve()
        source = path / "archive.sqlite"
        with closing(report.h.connection(source, create=True)) as db:
            for job, seconds in (("active US", 1), ("eod US A", 2), ("div US A", 3)):
                payload = b"[]"
                reserved = NOON + timedelta(seconds=seconds)
                received = reserved + timedelta(milliseconds=100)
                report.h.save(db, job, dict(job=job, status="ok", sha256=report.h.digest(payload),
                                          reserved=reserved.isoformat(), received=received.isoformat()), payload)
        checkpoint = dict(vintage=str(report.daily.VINTAGE), responses=2,
                          projection_key=["test", 2], source_sha256="source-digest")
        quality = path / "quality.json.gz"
        report.world_quality.write_snapshot(quality, dict(report_version=report.world_quality.VERSION,
                                                          checkpoint=checkpoint, projection_verified=True), [])
        run = acquisition()
        run["archive"]["responses"] = 3
        run["saved"]["reserved_at_or_after_window_close"] = 3
        maintenance = dict(stage="complete", finished=run["checked_utc"], issues=[],
                           database=dict(verified=True, responses=2, projection_key=["test", 2],
                                         prefix_sha256="source-digest"))
        run["recovery"] = dict(replay_verified_prefix=2, window_replay_verified_receipts=2,
                               restored_prefix=1, window_restored_receipts=1)
        verified = report.verified_batch(quality, DAY, maintenance, run, source)
        self.assertEqual((verified["checkpoint"], verified["replay_verified_responses"],
                          verified["replay_verified_history_responses"], verified["restored_responses_within_checkpoint"]),
                         (2, 2, 1, 1))
        self.assertEqual(verified["latest_receipt_utc_day"], str(DAY))
        self.assertEqual(verified["replay_verified_after_scheduled_close"], 2)
        run["saved"]["reserved_at_or_after_window_close"] = 1
        with self.assertRaisesRegex(ValueError, "count differs for responses after the scheduled close"):
            report.verified_batch(quality, DAY, maintenance, run, source)
        run["saved"]["reserved_at_or_after_window_close"] = 3
        run["recovery"]["window_replay_verified_receipts"] = 3
        with self.assertRaisesRegex(ValueError, "Independent archive counts"):
            report.verified_batch(quality, DAY, maintenance, run, source)
        maintenance["database"]["prefix_sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "same current replay-verified prefix"):
            report.verified_batch(quality, DAY, maintenance, run, source)

    def test_unexplained_quota_stop_is_not_assigned_to_provider(self):
        result = report.summarize(acquisition(), checkpoint(180), None, None, True)
        self.assertIn("recorded_quota_stop_cause_unconfirmed", result["acquisition"]["observed_constraints"])

    def test_bad_restore_checksum_and_slot_gap_are_rejected(self):
        data = checkpoint()
        data["history"].pop(f"calls/{DAY}-00")
        with self.assertRaisesRegex(ValueError, "checksum"):
            report.restored_slots(DAY, data, None, NOON)
        data["quota"]["count"] -= 1
        data["replay_checksum"] = backup.replay_checksum(data)
        with self.assertRaisesRegex(backup.Failure, "slot gap"):
            report.restored_slots(DAY, data, None, NOON)

    def test_build_reads_only_existing_observations(self):
        with (patch.object(report.window, "report", return_value=acquisition()),
              patch.object(report.window, "read_maintenance", return_value=None),
              patch.object(report.window, "read_json", side_effect=[checkpoint(), None]),
              patch.object(report.h, "_backup_status", side_effect=ValueError("stale")),
              patch.object(report.daily, "exchange") as pi,
              patch.object(backup, "restic") as restic):
            result = report.build(DAY)
        pi.assert_not_called()
        restic.assert_not_called()
        self.assertFalse(result["scheduled_backups_ready"])
        self.assertIn("scheduled_backup_not_current", result["acquisition"]["observed_constraints"])


if __name__ == "__main__":
    unittest.main()
