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
