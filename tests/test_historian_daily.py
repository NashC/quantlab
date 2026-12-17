import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import historian_daily as d
from quantlab import historian as h


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(d.resume, "BASE", self.base))
        self.enterContext(patch.object(h, "ROOT", self.base))
        (self.base/".lock").touch()
        self.path = self.base/f"{d.VINTAGE}.sqlite"
        self.clock = self.enterContext(patch.object(h, "now", return_value=datetime(2026,12,15,0,5,tzinfo=UTC)))
        self.ready = self.enterContext(patch.object(d.resume, "ensure_ready"))
        self.space = self.enterContext(patch.object(h, "space"))
        self.audit = self.enterContext(patch.object(d, "audit", return_value=2))
        self.exchange = self.enterContext(patch.object(d, "exchange", side_effect=self.reply))
        self.received = []
        self.n = 0
        self.stop = None
        self.code = 404
        db = h.connection(self.path, create=True)
        for name, rows in (("exchanges", [dict(Code=k) for k in ("US","TO","MONEY")]),
                           ("active US", [dict(Code="AAA",Type="ETF"),dict(Code="BBB",Type="ETF")])):
            h.save(db, name, *self.frame(name, rows))
        db.close()

    def frame(self, name, rows):
        self.n += 1
        stamp = (h.now()-timedelta(seconds=120-self.n)).isoformat()
        body = json.dumps(rows).encode()
        return dict(status="ok",job=name,sha256=h.digest(body),reserved=stamp,received=stamp,
                    length=len(body),available_before=180),body

    def reply(self, request):
        if request == "probe":
            return dict(status="ready",day=str(h.now().date()),first=str(d.FIRST),expires=str(d.EXPIRES),
                        group=d.GROUP,limit=d.LIMIT),b""
        jobs = request["jobs"]
        body = b""
        slot = None
        for name in [jobs] if isinstance(jobs, str) else jobs:
            self.received.append(name)
            if name == self.stop:
                if not self.code:
                    return dict(status="stop",reason="time or size"),body
                return dict(status="http",code=self.code),body
            rows = []
            if name == "active TO":
                rows = [dict(Code="OTHER")]
            elif name.startswith("eod "):
                rows = [dict(date="2026-11-11",open=4,low=4,high=5,close=4,adjusted_close=4,volume=1)]
            meta, raw = self.frame(name, rows)
            if isinstance(jobs, str):
                return meta,raw
            slot = slot or meta["reserved"]
            body += json.dumps(dict(meta,slot=slot)).encode()+b"\n"+raw
        return dict(status="group",count=len(jobs)),body

    def verify(self):
        db = h.connection(self.path)
        try:
            h.verify(db)
            return list(h.jobs(db))
        finally:
            db.close()

    def test_schedule_term_and_backup_exclusions(self):
        for time in ("2026-12-14T00:00","2026-12-15T00:28","2026-12-15T20:00",
                     "2026-12-19T13:52","2026-12-19T14:07","2027-01-10T00:00"):
            self.clock.return_value = datetime.fromisoformat(time).replace(tzinfo=UTC)
            self.assertEqual(d.run(),"outside_window")
        self.exchange.assert_not_called()
        self.audit.assert_not_called()
        self.assertIn("nash@pi5.local", d.SSH)
        self.assertNotIn("sudo", d.SSH)

    def test_worldwide_across_days_and_final_single(self):
        with patch.object(d,"LIMIT", 13):
            self.assertEqual(d.run(),"run_limit")
            self.assertEqual(d.run(),"run_limit")
            self.assertEqual(len(self.received),13)
            stopped = json.loads((self.base / "2026-12-15.json").read_bytes())
            self.assertEqual(stopped["reason_code"], "worldwide_run_limit")
        self.clock.return_value += timedelta(days=1)
        self.audit.return_value = 15
        self.assertEqual(d.run(),"eligible_queue_finished")
        self.assertEqual(self.received[-1],"splits TO OTHER")
        self.assertEqual(self.verify(),["active MONEY","delisted MONEY"])
        self.assertEqual(len(self.received),len(set(self.received)))
        self.clock.return_value += timedelta(days=1)
        self.assertEqual(d.run(),"eligible_queue_finished")
        self.assertEqual(self.audit.call_count,2)

    def test_empty_pilot_blocks_further_requests(self):
        self.stop = "div US AAA"
        with self.assertRaisesRegex(ValueError,"pilot"):
            d.run()
        self.assertEqual(d.run(),"stopped")
        self.clock.return_value += timedelta(days=1)
        self.audit.return_value = 8
        with self.assertRaisesRegex(ValueError,"pilot"):
            d.run()
        self.assertNotIn("eod US BBB", self.received)

    def test_partial_group_defers_only_refused_job(self):
        self.stop = "div US BBB"
        self.assertEqual(d.run(),"paused")
        self.assertIn("splits US BBB",self.verify())
        self.assertEqual(d.run(),"eligible_queue_finished")
        self.assertIn("div US BBB",self.verify())
        self.assertEqual(len(self.received),len(set(self.received)))

    def test_partial_group_resumes_after_resource_limit(self):
        self.stop, self.code = "div US BBB", None
        self.assertEqual(d.run(),"paused")
        self.stop = None
        self.assertEqual(d.run(),"eligible_queue_finished")
        self.assertEqual(self.received.count("eod US BBB"),1)
        self.assertEqual(self.verify(),["active MONEY","delisted MONEY"])

    def test_provider_stop_waits_for_next_day(self):
        self.stop, self.code = "div US BBB", 429
        self.assertEqual(d.run(),"provider_stop")
        self.assertEqual(d.run(),"provider_stop")
        self.assertEqual(self.received.count(self.stop),1)

    def test_safety_gates(self):
        self.ready.side_effect = ValueError("backup pending")
        with self.assertRaises(ValueError):
            d.run()
        self.ready.side_effect = None
        self.audit.side_effect = ValueError("restore failed")
        with self.assertRaises(ValueError):
            d.run()
        self.exchange.assert_not_called()
        self.audit.side_effect = None
        self.exchange.side_effect = subprocess.TimeoutExpired("ssh",1)
        with self.assertRaises(subprocess.TimeoutExpired):
            d.run()
        self.exchange.side_effect = self.reply
        self.assertEqual(d.run(),"eligible_queue_finished")
        self.assertEqual(self.audit.call_count,2)

    def test_ssh_failures_and_budget_refusal_remain_distinct(self):
        failures = (
            (255, b"ssh: connect to host unit-test port 22: Connection refused", "ssh_connection_failed"),
            (255, b"user@unit-test: Permission denied (publickey).", "ssh_authentication_failed"),
            (255, b"Host key verification failed.", "ssh_host_key_failed"),
            (1, b"Historian daily request rejected.", "pi_command_failed"),
        )
        for exit_code, diagnostic, cause in failures:
            with self.subTest(cause=cause):
                self.exchange.side_effect = subprocess.CalledProcessError(
                    exit_code, "ssh", stderr=diagnostic
                )
                with self.assertRaises(subprocess.CalledProcessError):
                    d.run()
                saved = json.loads((self.base / "2026-12-15.json").read_bytes())
                self.assertEqual(saved["state"], "unavailable")
                self.assertEqual(saved["reason_code"], cause)
                self.assertEqual(saved["requested"], 0)
                self.assertNotIn(diagnostic.decode(), json.dumps(saved))

        self.exchange.side_effect = lambda payload: (
            self.reply(payload) if payload == "probe" else ({"status": "budget"}, b"")
        )
        self.assertEqual(d.run(), "quota_stop")
        saved = json.loads((self.base / "2026-12-15.json").read_bytes())
        self.assertEqual(saved["reason_code"], "pi_budget_refused")
        self.assertNotIn("error", saved)
        self.assertNotIn("in_flight", saved)

    def test_killed_writer_must_await_new_restore_before_resuming(self):
        # Simulate exit after the first commit but before the next checkpoint.
        real_save = h.save
        def interrupted(*args, **kwargs):
            real_save(*args, **kwargs)
            raise KeyboardInterrupt
        with patch.object(h, "save", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
            d.run()
        self.assertEqual(len(self.received), 1)
        self.ready.side_effect = ValueError("backup pending")
        with self.assertRaisesRegex(ValueError, "backup pending"):
            d.run()
        self.ready.side_effect = None
        self.assertEqual(d.run(), "awaiting_restore")
        self.audit.side_effect = ValueError("snapshot still stale")
        with self.assertRaisesRegex(ValueError, "stale"):
            d.run()
        self.assertEqual(len(self.received), 1)
        self.audit.side_effect = None
        self.audit.return_value = 4
        with self.assertRaisesRegex(ValueError, "Unexpected restored"):
            d.run()
        self.audit.return_value = 3
        self.assertEqual(d.run(), "eligible_queue_finished")
        self.assertEqual(len(set(self.received)), len(self.received))
        self.assertEqual(self.verify(), ["active MONEY","delisted MONEY"])

    def test_uncertain_remote_delivery_never_repeats_on_next_wake(self):
        def timeout(request):
            reply = self.reply(request)
            if request != "probe":
                raise subprocess.TimeoutExpired("ssh", 450)
            return reply
        self.exchange.side_effect = timeout
        with self.assertRaises(subprocess.TimeoutExpired):
            d.run()
        self.assertEqual(d.run(), "provider_stop")
        self.assertEqual(len(self.received), 1)
        saved = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.assertEqual(saved["in_flight"], self.received)
        self.assertEqual(saved["reason_code"], "ssh_timeout")
        self.assertIn("No same-day replay", saved["reason"])

    def test_interrupted_group_cannot_replay_uncertain_tail(self):
        real_save = h.save
        def interrupted(db, job, *args, **kwargs):
            real_save(db, job, *args, **kwargs)
            if job == "eod US BBB":
                raise KeyboardInterrupt
        with patch.object(h, "save", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
            d.run()
        self.assertEqual(d.run(), "provider_stop")
        self.assertEqual(d.run(), "provider_stop")
        self.assertEqual(self.received.count("div US BBB"), 1)
        self.assertIn("div US BBB", self.verify())

    def test_interrupted_without_commit_or_unexpected_tail(self):
        with patch.object(h, "save", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            d.run()
        checkpoint = json.loads((self.base/"2026-12-15.json").read_bytes())
        with h.connection(self.path) as db:
            self.assertEqual(d.recover(db, checkpoint), "provider_stop")
        db.close()
        db = h.connection(self.path, create=True)
        try:
            other = "delisted TO" if self.received[0] != "delisted TO" else "delisted US"
            h.save(db, other, *self.frame(other, []))
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "Unexpected inventory"):
            d.run()
        self.assertEqual(len(self.received), 1)

    def test_dispatch_margin_and_reopening(self):
        for moment in ("2026-12-16T18:27:30", "2026-12-16T19:59:59",
                       "2026-12-19T13:51:45", "2026-12-19T14:42:00"):
            clock = datetime.fromisoformat(moment).replace(tzinfo=UTC)
            self.assertFalse(d.dispatch_open(clock, clock.date()))
        self.clock.return_value = datetime(2026, 12, 16, 18, 27, 58, tzinfo=UTC)
        self.assertEqual(d.run(), "paused")
        self.assertFalse(self.received)
        checkpoint = json.loads((self.base/"2026-12-16.json").read_bytes())
        self.assertEqual(checkpoint["requested"], 0)
        self.assertNotIn("in_flight", checkpoint)
        self.clock.return_value = self.clock.return_value.replace(minute=42)
        self.assertEqual(d.run(), "eligible_queue_finished")

    def test_sleep_during_dispatch_checkpoint_does_not_send(self):
        save = d.resume.checkpoint
        def slow(day, progress, state):
            save(day, progress, state)
            if state == "downloading":
                self.clock.return_value += timedelta(hours=1)
        with patch.object(d.resume, "checkpoint", side_effect=slow):
            self.assertEqual(d.run(), "paused")
        self.assertFalse(self.received)
        checkpoint = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.assertNotIn("in_flight", checkpoint)
        self.assertEqual(checkpoint["requested"], checkpoint["unreserved_units"])
        self.assertGreater(checkpoint["requested"], 0)
        self.assertEqual(d.run(), "eligible_queue_finished")

    def test_empty_reply_crossing_break_stays_charged_until_next_day(self):
        def late(request):
            if request != "probe" and isinstance(request["jobs"], list):
                self.clock.return_value = self.clock.return_value.replace(minute=28)
                raise ValueError("Invalid daily Pi frame")
            return self.reply(request)
        self.exchange.side_effect = late
        with self.assertRaisesRegex(ValueError, "Invalid daily Pi frame"):
            d.run()
        prior = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.assertTrue(prior["in_flight"])
        self.assertIsNone(prior["group_reserved_units"])
        self.exchange.reset_mock()
        self.clock.return_value = self.clock.return_value.replace(minute=42)
        self.assertEqual(d.run(), "stopped")
        self.exchange.assert_not_called()
        self.clock.return_value += timedelta(days=1)
        self.audit.return_value = prior["baseline"] + prior["directories"] + prior["histories"]
        self.received.clear()
        self.exchange.side_effect = self.reply
        self.assertEqual(d.run(), "eligible_queue_finished")
        jobs = prior["in_flight"]
        self.assertEqual(self.received[:len(jobs)], jobs)
        current = json.loads((self.base/"2026-12-16.json").read_bytes())
        self.assertEqual(current["prior_recovery"], dict(starts=prior["starts"],
                         saved_prefix=0, charged_group_units=len(jobs)))

    def test_preflight_cannot_sleep_through_a_backup(self):
        def preflight(clock):
            if self.ready.call_count == 2:
                self.clock.return_value = clock + timedelta(hours=1)
        self.ready.side_effect = preflight
        self.assertEqual(d.run(), "paused")
        self.assertFalse(self.received)

    def test_backup_window_begins_during_preflight(self):
        def preflight(clock):
            if self.ready.call_count == 2:
                self.clock.return_value = clock.replace(minute=28)
        self.ready.side_effect = preflight
        self.assertEqual(d.run(), "paused")
        self.assertFalse(self.received)

    def test_one_time_deferrals_and_daily_cap_persist(self):
        previous = self.base/"2026-12-14.json"
        previous.write_text(json.dumps(dict(vintage=str(d.VINTAGE), deferred={"active INDX":403})))
        with patch.object(d,"LIMIT", 4):
            self.assertEqual(d.run(), "run_limit")
            self.assertEqual(d.run(), "run_limit")
        self.assertNotIn("active INDX", self.received)
        self.assertEqual(len(self.received),4)
        self.assertIn("active INDX", self.verify())

    def test_stop_log_preserves_first_observation_across_backup_retries(self):
        start = self.clock.return_value
        self.ready.side_effect = ValueError("Check collector backup timestamp for checked")
        for minutes in (0, 10):
            self.clock.return_value = start + timedelta(minutes=minutes)
            with self.assertRaises(ValueError):
                d.run()
        self.ready.side_effect = None
        self.clock.return_value = start + timedelta(minutes=20)
        self.assertEqual(d.run(), "eligible_queue_finished")
        wait, done = json.loads((self.base/"2026-12-15.json").read_bytes())["stops"]
        self.assertEqual(wait["reason_code"], "backup_wait")
        self.assertEqual(wait["observations"], 2)
        self.assertEqual(wait["started"], start.isoformat())
        self.assertEqual(wait["last_observed"], (start + timedelta(minutes=10)).isoformat())
        self.assertEqual(wait["ended"], self.clock.return_value.isoformat())
        self.assertEqual(wait["local_requested_units"], 0)
        self.assertEqual(done["last_confirmed_job"], self.received[-1])
        self.assertEqual(done["saved_responses"], len(self.received))

    def test_partial_stop_preserves_reservation_and_confirmed_prefix(self):
        self.stop, self.code = "div US BBB", 429
        self.assertEqual(d.run(), "provider_stop")
        saved = json.loads((self.base/"2026-12-15.json").read_bytes())
        stop, = saved["stops"]
        self.assertEqual(stop["reason_code"], "provider_http_429")
        self.assertEqual(stop["next_action"], "reconcile_before_next_utc_window")
        self.assertEqual(stop["last_confirmed_job"], "eod US BBB")
        self.assertEqual(stop["saved_responses"], len(self.received)-1)
        self.assertEqual(stop["group_reserved_units"], 6)
        self.assertEqual(stop["local_requested_units"], saved["requested"])
        self.assertNotIn("ended", stop)

    def test_disk_stop_is_distinct_from_restore(self):
        self.ready.side_effect = ValueError("50 GiB floor or restore reserve reached")
        with self.assertRaises(ValueError):
            d.run()
        self.ready.side_effect = None
        self.audit.side_effect = ValueError("restore failed")
        with self.assertRaises(ValueError):
            d.run()
        stops = json.loads((self.base/"2026-12-15.json").read_bytes())["stops"]
        self.assertEqual([stop["reason_code"] for stop in stops], ["disk_reserve", "restore_check_failed"])
        self.assertTrue(all(stop["group_reserved_units"] is None for stop in stops))
        self.exchange.assert_not_called()

    def test_restart_prepared_group_rechecks_gates_without_charging(self):
        def interrupt(clock):
            if self.ready.call_count == 2:
                raise KeyboardInterrupt
        self.ready.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            d.run()
        before = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.assertEqual((before["state"], before["requested"]), ("checking", 0))
        from quantlab import world_monitor
        status, issues = world_monitor.acquisition(self.clock.return_value)
        self.assertEqual((status["state"], status["in_flight"], issues), ("checking", 0, []))
        self.assertNotIn("in_flight", before)
        self.assertEqual(self.received, [])
        self.ready.side_effect = ValueError("backup pending")
        with self.assertRaises(ValueError):
            d.run()
        self.assertFalse(self.received)
        self.ready.side_effect = None
        self.assertEqual(d.run(), "eligible_queue_finished")
        self.assertEqual(len(set(self.received)), len(self.received))

    def test_next_day_audits_interrupted_group_and_rejects_changed_tail(self):
        original = h.save
        def interrupt(db, job, *args, **kwargs):
            original(db, job, *args, **kwargs)
            if job == "eod US BBB":
                raise KeyboardInterrupt
        with patch.object(h, "save", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            d.run()
        path = self.base/"2026-12-15.json"
        prior = json.loads(path.read_bytes())
        self.clock.return_value += timedelta(days=1)
        self.audit.return_value = prior["baseline"]+prior["directories"]+prior["histories"]+1
        changed = dict(prior, in_flight=prior["in_flight"][:-1])
        path.write_text(json.dumps(changed))
        self.exchange.reset_mock()
        with self.assertRaisesRegex(ValueError, "archived reservation"):
            d.run()
        self.exchange.assert_not_called()
        self.assertEqual(json.loads(path.read_bytes())["requested"], prior["requested"])

    def test_next_day_requeues_only_missing_after_interrupted_write(self):
        original = h.save
        def interrupt(db, job, *args, **kwargs):
            original(db, job, *args, **kwargs)
            if job == "eod US BBB":
                raise KeyboardInterrupt
        with patch.object(h, "save", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            d.run()
        prior = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.clock.return_value += timedelta(days=1)
        self.audit.return_value = prior["baseline"]+prior["directories"]+prior["histories"]+1
        self.received.clear()
        self.assertEqual(d.run(), "eligible_queue_finished")
        self.assertEqual(self.received, prior["in_flight"][1:])
        current = json.loads((self.base/"2026-12-16.json").read_bytes())
        self.assertEqual(current["prior_recovery"]["saved_prefix"], 1)
        self.assertEqual(current["prior_recovery"]["charged_group_units"], len(prior["in_flight"]))

    def test_retry_only_explicit_unreserved_lookup_on_next_wake(self):
        def unavailable(request):
            if request == "probe":
                return self.reply(request)
            return dict(status="unreserved", reason="usage_lookup_transport"), b""
        self.exchange.side_effect = unavailable
        self.assertEqual(d.run(), "unavailable")
        self.assertFalse(self.received)
        self.exchange.side_effect = self.reply
        self.assertEqual(d.run(), "eligible_queue_finished")
        checkpoint = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.assertEqual(checkpoint["requested"], len(self.received)+1)
        self.assertEqual(checkpoint["unreserved_units"], 1)
        self.assertEqual(checkpoint["stops"][0]["group_reserved_units"], 0)
        self.assertEqual(len(self.received), len(set(self.received)))

    def test_paid_transport_remains_terminal_even_without_receipts(self):
        def failure(request):
            if request == "probe":
                return self.reply(request)
            return dict(status="stop", reason="transport"), b""
        self.exchange.side_effect = failure
        self.assertEqual(d.run(), "provider_stop")
        self.exchange.reset_mock()
        self.assertEqual(d.run(), "provider_stop")
        self.exchange.assert_not_called()
        stop, = json.loads((self.base/"2026-12-15.json").read_bytes())["stops"]
        self.assertEqual((stop["reason_code"], stop["group_reserved_units"]), ("paid_transport", 1))

    def test_unreserved_reply_with_body_never_retries(self):
        def malformed(request):
            if request == "probe":
                return self.reply(request)
            return dict(status="unreserved", reason="usage_lookup_transport"), b"unexpected"
        self.exchange.side_effect = malformed
        with self.assertRaisesRegex(ValueError, "Unexpected response"):
            d.run()
        self.exchange.reset_mock()
        self.assertEqual(d.run(), "stopped")
        self.exchange.assert_not_called()

    def test_fully_committed_group_reconciles_before_probe(self):
        real_checkpoint = d.resume.checkpoint
        def interrupt(day, progress, state):
            if state == "saved" and progress["histories"] == 3:
                raise KeyboardInterrupt
            real_checkpoint(day, progress, state)
        with patch.object(d.resume, "checkpoint", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            d.run()
        self.exchange.reset_mock()
        self.exchange.side_effect = subprocess.TimeoutExpired("ssh", 1)
        self.assertEqual(d.run(), "awaiting_restore")
        self.exchange.assert_not_called()
        saved = json.loads((self.base/"2026-12-15.json").read_bytes())
        self.assertEqual(saved["histories"], 3)
        self.assertEqual(saved["group_reserved_units"], 3)
        self.audit.return_value = saved["restore_count"]
        self.exchange.side_effect = self.reply
        self.assertEqual(d.run(), "eligible_queue_finished")
        self.assertEqual(len(self.received), len(set(self.received)))

    def test_corrupt_daily_checkpoint_cannot_inflate_allowance(self):
        path = self.base/"2026-12-15.json"
        progress = d.initial(self.clock.return_value.date())
        for change in (dict(requested=-1), dict(group=301), dict(requested=True),
                       dict(unreserved_units=1), dict(ends="2026-12-15T21:00:00+00:00")):
            path.write_text(json.dumps(dict(progress, **change)))
            with self.assertRaisesRegex(ValueError, "Invalid acquisition checkpoint"):
                d.run()
        self.exchange.assert_not_called()
