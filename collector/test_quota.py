"""Synthetic shared-account tests. No network, credentials or real pacing delays."""
import fcntl
import json
import multiprocessing
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import collect as c


NOON = datetime(2026, 12, 19, 12, tzinfo=UTC)
POLICY = dict(tier="historian", starts="2026-12-19", expires="2026-12-20", local_limit=200)


def compete(root, ready, results):
    with patch.object(c, "now", return_value=NOON):
        ready.wait(timeout=10)
        try:
            c.reserve(root)
        except c.Reject as error:
            results.put(str(error))
        else:
            results.put("reserved")


class QuotaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "subscription.json"
        self.enterContext(patch.object(c, "SUBSCRIPTION", self.config))
        self.calls = self.root / "calls"
        self.clock = NOON
        self.enterContext(patch.object(c, "now", side_effect=lambda: self.clock))
        self.sleep = self.enterContext(patch.object(c.time, "sleep", side_effect=self.advance))

    def advance(self, seconds):
        self.clock += timedelta(seconds=seconds)

    def seed(self, count, *, interval=7):
        self.calls.mkdir()
        for i in range(count):
            stamp = self.clock - timedelta(seconds=(count - i) * interval)
            path = self.calls / f"{stamp.date()}-{i:02}"
            path.write_text(json.dumps({"reserved": stamp.isoformat().replace("+00:00", "Z")}))

    def test_only_trusted_configuration_can_raise_the_limit(self):
        self.assertIsNone(c.load_subscription())
        self.config.write_text(json.dumps(POLICY))
        info = SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o644, st_size=self.config.stat().st_size)
        with patch.object(c.os, "fstat", return_value=info):
            self.assertEqual(c.load_subscription(), POLICY)
            info.st_uid = 501
            with self.assertRaisesRegex(c.Reject, "Unsafe"):
                c.reserve(self.root)
            info.st_uid = 0
            info.st_mode |= 0o020
            with self.assertRaisesRegex(c.Reject, "Unsafe"):
                c.reserve(self.root)
            info.st_mode &= ~0o020
            for data in ("{", "null", '{"tier":"free", "tier":"historian"}',
                         json.dumps(dict(POLICY, starts="20261219")), json.dumps(dict(POLICY, extra=1))):
                self.config.write_text(data)
                with self.assertRaises(c.Reject):
                    c.reserve(self.root)
        self.config.rename(self.root / "other")
        self.config.symlink_to(self.root / "other")
        with self.assertRaises(c.Reject):
            c.reserve(self.root)
        self.assertFalse(self.calls.exists())

    def test_shared_paid_limit_counts_prior_reservations_and_replays_after_removal(self):
        self.seed(18)
        with patch.object(c, "load_subscription", return_value=POLICY):
            with c.account(self.root, backfill="budget") as quota:
                status = quota.status()
                self.assertEqual(status["subscription"], POLICY)
                self.assertEqual((status["local_limit"], status["remaining"]), (200, 182))
                self.assertEqual(status["provider_limit"], 100_000)
                with self.assertRaisesRegex(c.Reject, "exhausted"):
                    quota.reserve()
            with c.account(self.root) as quota:
                for _ in range(181):
                    quota.reserve()
            last = c.reserve(self.root)
            self.assertEqual((last["reserved"], last["remaining"]), (200, 0))
            with self.assertRaisesRegex(c.Reject, "exhausted"):
                c.reserve(self.root)
        self.assertEqual(len(c.Quota(self.root, None).times), 200)
        self.assertEqual((self.calls / "2026-12-19-199").read_bytes(),
                         c.reservation_bytes(last["reserved_at"], dict(reversed(POLICY.items()))))
        with c.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining"], 0)
            with self.assertRaisesRegex(c.Reject, "exhausted"):
                quota.reserve()
        self.advance(86400)
        self.assertEqual(c.reserve(self.root)["remaining"], 17)

    def test_paid_limit_starts_and_expires_at_utc_midnight_during_pacing(self):
        self.clock = NOON.replace(day=18, hour=23, minute=59, second=58)
        with patch.object(c, "load_subscription", return_value=POLICY), c.account(self.root) as quota:
            self.assertIsNone(quota.status()["subscription"])
            quota.reserve()
            quota.reserve()
            self.assertEqual(quota.status()["remaining"], 199)
            self.clock = NOON.replace(hour=23, minute=59, second=58)
            quota.reserve()
            quota.reserve()
            status = quota.status()
            self.assertEqual((status["provider_limit"], status["remaining"]), (20, 17))
            self.assertIsNone(status["subscription"])
        self.assertEqual(len(c.Quota(self.root, None).times), 4)
        self.assertNotIn("subscription", c.read(self.calls / "2026-12-20-00"))

    def test_version_two_can_continue_across_the_old_slot_boundary(self):
        upgraded = dict(POLICY, policy_version=2, local_limit=500)
        self.calls.mkdir()
        for index in range(200):
            stamp = (NOON - timedelta(seconds=(200 - index) * 7)).isoformat()
            (self.calls / f"2026-12-19-{index:02}").write_bytes(c.reservation_bytes(stamp, POLICY))
        with patch.object(c, "load_subscription", return_value=upgraded), c.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining"], 300)
            quota.reserve()
            self.assertEqual(quota.status()["remaining"], 299)
            self.assertEqual(quota.status()["reserved_units"], 201)
        latest = self.calls / "2026-12-19-200"
        self.assertEqual(c.read(latest)["subscription"], upgraded)
        self.assertEqual(len(c.Quota(self.root, None).times), 201)

    def test_counted_group_cost_caps_paid_day_before_the_slot_limit(self):
        policy = dict(POLICY, policy_version=2, local_limit=500, max_batch=400)
        group = dict(units=400, jobs_sha256="a" * 64)
        self.calls.mkdir()
        for index in range(199):
            stamp = (NOON - timedelta(seconds=(199 - index) * 7)).isoformat()
            (self.calls / f"2026-12-19-{index:02}").write_bytes(c.reservation_bytes(stamp, policy, group))
        with patch.object(c, "load_subscription", return_value=policy), c.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining_units"], 400)
            quota.reserve(batch=group)
            self.assertEqual(quota.status()["remaining"], 300)
            self.assertEqual(quota.status()["remaining_units"], 0)
            with self.assertRaisesRegex(c.Reject, "paid call limit"):
                quota.reserve()
        self.assertEqual(c.Quota(self.root, None).units[NOON.date()], 80_000)
        (self.calls / "2026-12-19-200").write_bytes(
            c.reservation_bytes((NOON + timedelta(seconds=7)).isoformat(), policy))
        with self.assertRaisesRegex(c.Reject, "paid call limit"):
            c.Quota(self.root, None)

    def test_upgrade_does_not_reset_either_dated_allowance(self):
        self.clock = NOON.replace(day=13)
        self.seed(18)
        for first, end, purpose in c.BACKFILLS:
            with c.account(self.root, backfill=purpose) as quota:
                for _ in range(first, end):
                    quota.reserve()
        policy = dict(POLICY, starts="2026-12-13", local_limit=61)
        with patch.object(c, "load_subscription", return_value=policy):
            with c.account(self.root) as quota:
                self.assertEqual(quota.status()["remaining"], 1)
                quota.reserve()
            with self.assertRaisesRegex(c.Reject, "exhausted"):
                c.reserve(self.root)
        self.assertEqual(len(c.Quota(self.root, None).times), 61)
        self.assertEqual(c.read(self.calls / "2026-12-13-60")["subscription"], policy)
        with self.assertRaisesRegex(c.Reject, "exhausted"):
            c.reserve(self.root)

    def test_replay_rejects_invalid_paid_terms_without_reading_live_configuration(self):
        self.seed(19)
        last = self.calls / "2026-12-19-18"
        stamp = c.read(last)["reserved"]
        for update in ({"tier": "unknown"}, {"local_limit": True}, {"local_limit": 18},
                       {"local_limit": 201}, {"local_limit": 19.5}, {"starts": "2026-12-20"},
                       {"policy_version": True}, {"policy_version": 3},
                       {"policy_version": 2, "local_limit": 501},
                       {"expires": "2026-12-19"}, {"starts": "2026-12-20", "expires": "2026-12-21"},
                       {"starts": "2026-12-17", "expires": "2026-12-18"}):
            with self.subTest(update=update):
                last.write_bytes(c.reservation_bytes(stamp, dict(POLICY, **update)))
                with self.assertRaises(c.Reject):
                    c.Quota(self.root, None)
        last.write_bytes(c.reservation_bytes(stamp, dict(POLICY, local_limit=19)))
        self.config.write_text("broken")
        self.assertEqual(len(c.Quota(self.root, None).times), 19)
        (self.calls / "2026-12-19-19").write_bytes(
            c.reservation_bytes(NOON.isoformat(), dict(POLICY, local_limit=19)))
        with self.assertRaisesRegex(c.Reject, "Invalid quota history"):
            c.Quota(self.root, None)

    def test_two_processes_share_the_last_call(self):
        self.seed(17)
        ctx = multiprocessing.get_context("spawn")
        ready = ctx.Barrier(2)
        results = ctx.Queue()
        workers = [ctx.Process(target=compete, args=(self.root, ready, results)) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=15)
            if worker.is_alive():
                worker.kill()
                worker.join()
            self.assertEqual(worker.exitcode, 0)
        self.assertCountEqual([results.get(timeout=1) for _ in workers],
                              ["reserved", "Local daily quota exhausted"])
        self.assertEqual(len(list(self.calls.iterdir())), 18)

    def test_tail_loss_or_plausible_timestamp_edit_cannot_reopen_budget(self):
        self.seed(17)
        c.reserve(self.root)
        last = self.calls / "2026-12-19-17"
        last.unlink()
        with self.assertRaisesRegex(c.Reject, "checkpoint"):
            c.reserve(self.root)
        last.write_text('{"reserved": "2026-12-19T11:59:59Z"}')
        with self.assertRaisesRegex(c.Reject, "checkpoint"):
            with c.account(self.root):
                self.fail("altered history accepted")

    def test_unconfirmed_write_charges_slot_but_never_sends(self):
        c.reserve(self.root)
        with c.account(self.root) as quota, patch.object(c, "request") as send, \
                patch.object(c.os, "replace", side_effect=OSError("power failure")):
            with self.assertRaises(OSError):
                c.fetch(quota, "SPY", "eod", "", "", b"test", NOON + c.DAY)
            send.assert_not_called()
        with c.account(self.root) as quota:
            self.assertEqual(quota.status()["reserved"], 2)
            quota.reserve()
        self.assertEqual(c.reserve(self.root)["reserved"], 4)

    def test_long_retry_after_is_shared_across_process_restarts(self):
        with c.account(self.root) as quota, patch.object(c, "request", return_value=(429, "600", b"")) as send:
            with self.assertRaisesRegex(c.Reject, "Retry-After"):
                c.fetch(quota, "SPY", "eod", "", "", b"test", NOON + c.DAY)
            send.assert_called_once()
        with self.assertRaisesRegex(c.Reject, "Retry-After"):
            c.reserve(self.root)
        self.sleep.assert_not_called()
        with c.account(self.root) as quota:
            status = quota.status()
            self.assertEqual(status["reserved"], 1)
            self.assertEqual(status["next_allowed_at"], (NOON + timedelta(minutes=10)).isoformat())
        self.advance(550)
        self.assertEqual(c.reserve(self.root)["reserved"], 2)
        self.sleep.assert_called_once_with(50)

    def test_malformed_retry_after_fails_closed_without_exposing_header(self):
        for header in ("private text", "9" * 100):
            with self.subTest(header=header), c.account(self.root) as quota, \
                    patch.object(c, "request", return_value=(429, header, b"")) as send:
                with self.assertRaisesRegex(c.Reject, "^Invalid Retry-After header$"):
                    c.fetch(quota, "SPY", "eod", "", "", b"test", NOON + c.DAY)
                send.assert_called_once()
            self.assertEqual(c.reserve(self.root)["reserved_at"], self.clock.isoformat())
            self.sleep.assert_called_with(10)

    def test_corrupt_checkpoint_does_not_spend(self):
        c.reserve(self.root)
        marker = self.root / ".quota.json"
        before = json.loads(marker.read_bytes())
        for update in ({"count": -1}, {"retry_at": "2026-12-20T00:02:00"}, {"digest": "wrong"}):
            marker.write_text(json.dumps(dict(before, **update)))
            with self.assertRaisesRegex(c.Reject, "checkpoint"):
                c.reserve(self.root)
        self.assertEqual(len(list(self.calls.iterdir())), 1)

    def test_final_retry_after_survives_midnight(self):
        self.clock = NOON.replace(hour=23, minute=59)
        with c.account(self.root) as quota, patch.object(c, "request", side_effect=[
                (429, None, b""), (429, None, b""), (429, "Sun, 20 Dec 2026 00:02:00 GMT", b"")]):
            with self.assertRaisesRegex(c.Reject, "HTTP 429"):
                c.fetch(quota, "SPY", "eod", "", "", b"test", NOON + c.DAY)
        self.advance(30)
        result = c.reserve(self.root)
        self.assertEqual(result["reserved_at"], "2026-12-20T00:02:00+00:00")
        self.assertEqual(result["reserved"], 1)

    def test_deadline_shorter_than_pacing_does_not_sleep_or_spend(self):
        with c.account(self.root) as quota:
            quota.reserve()
            with self.assertRaisesRegex(c.Reject, "deadline"):
                quota.reserve(cutoff=NOON + timedelta(seconds=3))
            self.assertEqual(quota.status()["reserved"], 1)
        self.sleep.assert_not_called()

    def test_impossible_weekend_does_not_open_a_partial_attempt(self):
        self.clock = c.window(NOON)[1].astimezone(UTC) - timedelta(seconds=29)
        with patch.object(c, "token", side_effect=AssertionError):
            with self.assertRaisesRegex(c.Reject, "deadline"):
                c.collect(self.root)
        self.assertFalse((self.root / "weeks/2026-12-19").exists())
        self.assertFalse(self.calls.exists())

    def test_lock_excludes_exporter_and_stale_handles(self):
        with c.account(self.root) as quota:
            with (self.root / ".lock").open("rb") as export:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(export, fcntl.LOCK_SH | fcntl.LOCK_NB)
        with self.assertRaisesRegex(c.Reject, "lock"):
            quota.reserve()
        self.assertFalse(self.calls.exists())

    def test_restart_preserves_usage_and_pacing_despite_changed_mtime(self):
        c.reserve(self.root)
        path = self.calls / "2026-12-19-00"
        data = path.read_bytes()
        os.utime(path, (0, 0))
        with c.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining"], 17)
            self.assertEqual(quota.reserve(), NOON + timedelta(seconds=6.1))
        self.sleep.assert_called_once_with(6.1)
        self.assertEqual(path.read_bytes(), data)

    def test_tight_legacy_reservations_respect_rolling_minute(self):
        self.seed(10, interval=1)
        c.reserve(self.root)
        self.sleep.assert_called_once_with(50)

    def test_utc_reset_during_sleep_does_not_carry_over_unused_calls(self):
        self.clock = datetime(2026, 12, 12, 23, 59, 58, tzinfo=UTC)
        with c.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining"], 12)
            quota.reserve()
            self.assertEqual(quota.status()["remaining"], 11)
            quota.reserve()
            self.assertEqual(quota.status()["remaining"], 17)
        self.sleep.assert_called_once_with(6.1)
        self.assertEqual(sorted(p.name for p in self.calls.iterdir()),
                         ["2026-12-12-00", "2026-12-13-00"])

    def test_retries_charge_before_each_send_and_stop_at_budget(self):
        self.seed(16)
        attempts = []

        def transient(*args):
            attempts.append(len(list(self.calls.iterdir())))
            if len(attempts) == 1:
                raise TimeoutError
            return 429, "30", b""

        with patch.object(c, "request", side_effect=transient):
            with c.account(self.root) as quota, self.assertRaisesRegex(c.Reject, "quota"):
                c.fetch(quota, "BIL", "div", "", "", b"synthetic", NOON + c.DAY)
        self.assertEqual(attempts, [17, 18])
        with c.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining"], 0)

    def test_weekly_preflight_blocks_without_start_and_allows_retry_after_reset(self):
        self.advance(3 * 3600)
        self.seed(13)
        week = self.root / "weeks/2026-12-19"
        with patch.object(c, "token", side_effect=AssertionError), \
                patch.object(c, "request", side_effect=AssertionError):
            with self.assertRaisesRegex(c.Reject, "Insufficient daily quota"):
                c.collect(self.root)
            self.assertFalse(week.exists())
            self.assertEqual(len(list(self.calls.iterdir())), 13)
            self.advance(10 * 3600)
            with patch.object(c, "capture", return_value="collected") as capture:
                self.assertEqual(c.collect(self.root), "collected")
                capture.assert_called_once()
                self.assertTrue((week / "started.json").is_file())

    def test_external_attempt_cannot_wait_into_next_utc_day(self):
        self.clock = datetime(2026, 12, 19, 23, 59, 59, tzinfo=UTC)
        c.reserve(self.root)
        with self.assertRaisesRegex(c.Reject, "deadline"):
            c.reserve(self.root)
        self.assertEqual(len(list(self.calls.iterdir())), 1)

    def test_interrupted_attempt_stays_charged(self):
        with self.assertRaises(KeyboardInterrupt):
            with c.account(self.root) as quota:
                quota.reserve()
                raise KeyboardInterrupt
        with c.account(self.root) as quota:
            self.assertEqual(quota.status()["reserved"], 1)

    def test_regressed_clock_and_short_sleep_block_new_reservations(self):
        c.reserve(self.root)
        self.advance(-1)
        with self.assertRaisesRegex(c.Reject, "Clock"):
            c.reserve(self.root)
        self.advance(1)
        self.sleep.side_effect = None
        with self.assertRaisesRegex(c.Reject, "pacing"):
            c.reserve(self.root)
        self.assertEqual(len(list(self.calls.iterdir())), 1)

    def test_reject_malformed_gapped_and_inconsistent_history_without_spending(self):
        self.seed(1)
        valid = '{"reserved": "2026-12-19T11:59:59Z"}'
        for filename, data in [("2026-12-19-02", valid), (".pending-corrupt", valid),
                               ("2026-12-19-01", "{"), ("2026-12-19-01", "{}"),
                               ("2026-12-19-01", '{"reserved": "2026-12-19T11:59:59"}'),
                               ("2026-12-19-01", '{"reserved": "2026-12-19T10:00:00Z"}'),
                               ("2026-12-19-01", '{"reserved": "2026-12-18T11:59:59Z"}')]:
            with self.subTest(filename=filename, data=data):
                path = self.calls / filename
                path.write_text(data)
                with self.assertRaisesRegex(c.Reject, "quota"):
                    c.reserve(self.root)
                self.assertEqual(len(list(self.calls.iterdir())), 2)
                self.assertEqual(path.read_text(), data)
                path.unlink()

    def test_cli_check_and_external_reservation_need_no_credentials(self):
        def run(flag):
            with patch.object(c.sys, "argv", ["collect.py", flag, str(self.root)]):
                with redirect_stdout(StringIO()) as output:
                    c.main()
                return json.loads(output.getvalue())

        with patch.object(c, "token", side_effect=AssertionError), \
                patch.object(c, "request", side_effect=AssertionError), patch.object(c.os, "umask"):
            self.assertEqual(run("--quota")["remaining"], 18)
            self.assertFalse(self.calls.exists())
            self.assertEqual(run("--reserve")["remaining"], 17)
            self.assertEqual(run("--quota")["reserved"], 1)
            self.assertFalse((self.root / "weeks").exists())


if __name__ == "__main__":
    unittest.main()
