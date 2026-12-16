"""Synthetic Pi reservation, sealed receipt, restore and Mac replay. No network."""
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pi_scheduler as s
from quantlab import historian as h


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.spool, self.inbox = self.root/"stage", self.root/"inbox"
        for p in (self.spool, self.inbox):
            p.mkdir(mode=0o700)
        self.key, self.cert = self.root/"key", self.root/"cert"
        self.cert.write_bytes(b"fixture")
        self.cert.chmod(0o600)
        self.start = datetime(2026, 12, 16, 1, 4, tzinfo=UTC)
        self.jobs = ["eod US AAA", "div US AAA", "splits US AAA"]
        self.plan = dict(vintage="2026-12-13", prefix=2, prefix_sha256="a"*64, jobs=self.jobs)
        self.epoch = s.validate(self.plan)
        self.evidence = dict(epoch=self.epoch, restored_prefix=2, restored_sha256="a"*64,
                             idle_sha256="b"*64, vault_sha256="c"*64, day="2026-12-16")
        self.gate = dict(ready=True, epoch=self.epoch, checked=self.start,
                         research=self.start, collector=self.start)
        policy = dict(tier="historian", starts="2026-12-13", expires="2027-01-10",
                      local_limit=200, max_batch=300)
        w = s.worker
        self.enterContext(patch.object(w, "_approved", return_value=self.evidence))
        self.enterContext(patch.object(w.c, "load_subscription", return_value=policy))
        self.enterContext(patch.object(w.h.daily, "check_activation"))
        self.enterContext(patch.object(w.c, "now", return_value=self.start))
        self.enterContext(patch.object(w.c, "token", return_value=b"fake-credential"))
        self.enterContext(patch.object(w.time, "sleep"))
        self.remote = self.enterContext(patch.object(s.pi_vault, "preflight"))
        self.get = self.enterContext(patch.object(w, "get"))
        self.get.side_effect = self.fetch
        self.protect = self.enterContext(patch.object(s.pi_vault, "protect"))
        w.prepare_pi(self.root, self.plan, evidence=self.evidence)

    def fetch(self, path, *args):
        if path == "user":
            return 200, None, json.dumps(dict(apiRequestsDate="2026-12-16", apiRequests=12,
                                              dailyRateLimit=100000)).encode()
        s.worker.c.now.return_value += timedelta(milliseconds=200)
        return 200, None, b"[]"

    def tick(self):
        return s.tick(self.root, self.spool, self.cert, self.plan, gate=lambda _: self.gate,
                      vault=dict(repository_id="d"*64), restore_bytes=0)

    def test_calendar(self):
        for now in [self.start.replace(minute=28), self.start.replace(hour=20),
                    self.start.replace(day=19, hour=13, minute=52), self.start.replace(day=19, hour=14),
                    datetime(2027, 1, 10, tzinfo=UTC)]:
            self.assertIsNone(s.window(now))
        self.assertEqual(s.window(self.start)[1].minute, 33)

    def test_stale_or_unavailable_backup_never_dispatches(self):
        self.gate["research"] -= timedelta(hours=1)
        with self.assertRaises(ValueError):
            self.tick()
        self.remote.side_effect = ValueError("missing remote")
        with self.assertRaises(ValueError):
            self.tick()
        self.get.assert_not_called()

    @unittest.skipUnless(shutil.which("restic"), "requires local restic")
    def test_staged_group_requires_independent_restore(self):
        subprocess.run([s.pi_stage.OPENSSL, "req", "-x509", "-newkey", "rsa:3072", "-nodes",
                        "-days", "1", "-subj", "/CN=offline", "-keyout", str(self.key),
                        "-out", str(self.cert)], check=True, capture_output=True)
        self.protect.side_effect = lambda path, **_: s.pi_vault._rehearse(path, self.root/"repo")
        with self.assertRaisesRegex(ValueError, "independent restore"):
            self.tick()
        with self.assertRaisesRegex(s.worker.c.Reject, "pending delivery"):
            self.tick()
        self.assertEqual(self.get.call_count, 4)
        sealed, = self.spool.glob("*.cms")
        received = s.pi_stage.sync(sealed, self.inbox, self.key)
        header, _, body = s.pi_stage.read(received, self.key).partition(b"\n")
        with closing(h.connection(self.root/"trial.sqlite", create=True)) as db:
            h.receive_group(db, self.jobs, reply=(json.loads(header), body))
            self.assertEqual(db.execute("SELECT job FROM responses ORDER BY rowid").fetchall(),
                             [(job,) for job in self.jobs])
        self.assertTrue(sealed.exists())

    def test_verified_dispatch_advances_once(self):
        sealed = self.spool/"synthetic"
        sealed.write_bytes(b"fixture")
        self.protect.return_value = dict(verified=True, restored=True, repository_id="d"*64,
                                         filename=sealed.name, snapshot="e"*64, bytes=7, sha256=s.digest(b"fixture"))
        self.enterContext(patch.object(s.pi_stage, "encrypt"))
        with patch.object(s.pi_stage, "stage", return_value=sealed), patch.object(s.pi_stage, "preflight"):
            self.assertEqual(self.tick(), "restored")
            self.assertEqual(self.tick(), "complete")
        self.assertEqual(self.get.call_count, 4)

    def test_unusable_recipient_does_not_spend(self):
        with self.assertRaisesRegex(ValueError, "encryption"):
            self.tick()
        self.get.assert_not_called()

    def test_wrong_restored_filename(self):
        path = self.spool / "sample"
        path.write_bytes(b"fixture")
        proof = dict(verified=True, restored=True, repository_id="d"*64, filename="different",
                     snapshot="e"*64, bytes=7, sha256=s.digest(b"fixture"))
        with self.assertRaisesRegex(ValueError, "independent restore"):
            s.verify_restore(proof, path, dict(repository_id="d"*64))
