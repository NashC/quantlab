"""Offline only. No installed pin, provider key, network, or live ledger."""
import json
import sqlite3
import tempfile
from contextlib import closing
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import historian_request as worker


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.start = datetime(2026, 12, 17, 1, 0, tzinfo=UTC)
        self.jobs = ["eod US AAA", "div US AAA", "splits US AAA", "eod US BBB"]
        self.plan = dict(vintage="2026-12-13", prefix=21133, prefix_sha256="a"*64, jobs=self.jobs)
        self.epoch = worker._epoch(self.plan)
        self.pin = dict(epoch=self.epoch, restored_prefix=21133, restored_sha256="a"*64,
                        idle_sha256="b"*64, vault_sha256="c"*64, day="2026-12-17")
        self.enterContext(patch.object(worker, "HANDOFF", self.root / "operator.json"))
        self.enterContext(patch.object(worker, "_approved", return_value=self.pin))
        self.enterContext(patch.object(worker.c, "now", return_value=self.start))
        self.enterContext(patch.object(worker.time, "sleep"))
        self.enterContext(patch.object(worker.c, "load_subscription", return_value=dict(
            tier="historian", starts="2026-12-13", expires="2027-01-10", local_limit=200, max_batch=400)))
        self.enterContext(patch.object(worker.h.daily, "check_activation"))
        self.enterContext(patch.object(worker.c, "token", return_value=b"fake"))
        self.get = self.enterContext(patch.object(worker, "get"))
        self.profile = 200, None, json.dumps(dict(apiRequestsDate=self.pin["day"], apiRequests=10,
                                                   dailyRateLimit=100000)).encode()

    def arm(self):
        worker.prepare_pi(self.root, self.plan, evidence=self.pin)

    def request(self, jobs):
        return worker.handle_pi(self.root, jobs, window=(self.start, self.start+timedelta(minutes=15)),
                                epoch=self.epoch)

    def ack(self):
        worker.ack_pi(self.root, self.jobs[:2], epoch=self.epoch, snapshot="d"*64, sha256="e"*64)

    def test_two_sided_fence(self):
        with self.assertRaises(worker.c.Reject):
            self.request(self.jobs)
        worker.HANDOFF.touch()
        with self.assertRaises(worker.c.Reject):
            worker.handle(self.root, self.jobs)
        self.arm()
        worker.HANDOFF.unlink()
        with self.assertRaises(worker.c.Reject):
            worker.handle(self.root, self.jobs)
        with self.assertRaises(FileExistsError):
            self.arm()
        self.get.assert_not_called()

    def test_pin_and_order(self):
        with self.assertRaises(worker.c.Reject):
            worker.prepare_pi(self.root, self.plan, evidence=dict(self.pin, restored_prefix=21134))
        self.arm()
        with self.assertRaises(worker.c.Reject):
            self.request(self.jobs[::-1])
        with self.assertRaises(worker.c.Reject):
            worker.cursor_pi(self.root, epoch="f"*64)
        self.get.assert_not_called()

    def test_ack_and_replay(self):
        self.arm()
        self.get.side_effect = [self.profile, (200,None,b"[]"), (200,None,b"[]")]
        self.assertEqual(self.request(self.jobs[:2])[0]["status"], "group")
        with self.assertRaises(worker.c.Reject):
            self.request(self.jobs)
        with self.assertRaises(worker.c.Reject):
            worker.cursor_pi(self.root, epoch=self.epoch)
        self.ack()
        self.assertEqual(worker.cursor_pi(self.root, epoch=self.epoch), 2)
        with self.assertRaises(worker.c.Reject):
            self.request(self.jobs[:2])
        self.assertEqual(self.get.call_count, 3)

    def test_interrupted_before_reservation(self):
        self.arm()
        self.get.return_value = self.profile
        with patch.object(worker.c.Quota, "reserve", side_effect=OSError), self.assertRaises(OSError):
            self.request(self.jobs)
        with self.assertRaises(worker.c.Reject):
            self.request(self.jobs)
        self.assertEqual(self.get.call_count, 1)

    def test_partial_cannot_acknowledge_or_replay(self):
        self.arm()
        self.get.side_effect = [self.profile, (200,None,b"[]"), TimeoutError()]
        self.assertEqual(self.request(self.jobs[:2])[0]["status"], "stop")
        with self.assertRaises(worker.c.Reject):
            self.ack()
        with self.assertRaises(worker.c.Reject):
            self.request(self.jobs[:2])
        self.assertEqual(self.get.call_count, 3)

    def test_stale_owner_state_cannot_replay_paid_group(self):
        self.arm()
        state = self.root / worker.OWNER
        original = state.read_bytes()
        self.get.side_effect = [self.profile, (200,None,b"[]"), (200,None,b"[]")]
        self.request(self.jobs[:2])
        self.ack()
        state.write_bytes(original)
        with self.assertRaisesRegex(worker.c.Reject, "ledger mismatch"):
            self.request(self.jobs[:2])
        self.assertEqual(self.get.call_count, 3)

    def test_usage_probe_crosses_backup_break(self):
        self.arm()
        self.start = self.start.replace(minute=27, second=59)
        worker.c.now.return_value = self.start
        def lookup(*_):
            worker.c.now.return_value = self.start + timedelta(seconds=1)
            return self.profile
        self.get.side_effect = lookup
        with self.assertRaisesRegex(worker.c.Reject, "elapsed"):
            self.request(self.jobs)
        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(worker.cursor_pi(self.root, epoch=self.epoch), 0)

    def test_invalid_day_cannot_select_a_ledger_glob(self):
        self.pin["day"] = "2026-12-17*"
        with self.assertRaises(worker.c.Reject):
            self.arm()
        self.assertFalse((self.root / worker.OWNER).exists())

    def test_failed_free_usage_check_consumes_only_local_units(self):
        self.arm()
        self.get.side_effect = TimeoutError()
        self.assertEqual(self.request(self.jobs)[0]["status"], "unreserved")
        self.assertEqual(worker.cursor_pi(self.root, epoch=self.epoch), 0)
        with closing(sqlite3.connect(self.root / worker.OWNER)) as db, db:
            self.assertEqual(db.execute("SELECT sum(units) FROM attempts").fetchone(), (4,))
            db.executemany("INSERT INTO attempts VALUES (0,300)", [()]*179)
            db.execute("INSERT INTO attempts VALUES (0,296)")
        with self.assertRaisesRegex(worker.c.Reject, "requested-unit limit"):
            self.request(self.jobs)
        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(worker._ledger_batches(self.root, self.pin["day"]), [])
