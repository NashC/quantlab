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
import pi_recovery as recovery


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

    def recipient(self):
        subprocess.run([s.pi_stage.OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=offline", "-keyout", str(self.key),
                        "-out", str(self.cert)], check=True, capture_output=True)
        self.key.chmod(0o600)
        self.cert.chmod(0o600)

    def test_capture_repeated_attempt_and_verify_restored_state(self):
        self.recipient()
        def restored(path, **kwargs):
            return dict(verified=True, restored=True, repository_id="d"*64, filename=path.name,
                        snapshot="e"*64, bytes=path.stat().st_size, sha256=kwargs["expected_sha256"])
        self.protect.side_effect = restored
        self.get.side_effect = TimeoutError()
        self.assertEqual(self.tick(), "stopped")
        self.get.side_effect = self.fetch
        self.assertEqual(self.tick(), "restored")
        raw = recovery.capture(self.root, self.spool)
        expected = s.digest(raw)
        state = self.root / "state"
        state.mkdir(mode=0o700)
        checkpoint = s.pi_stage.stage(state, expected, raw, self.cert)
        copied = s.pi_stage.read(checkpoint, self.key)
        sealed, = self.spool.glob("*.cms")
        s.pi_stage.sync(sealed, self.inbox, self.key)
        report = recovery.verify(copied, expected, self.evidence, self.inbox, self.root, key=self.key)
        self.assertEqual(report, dict(cursor=3, pending=False, requested=6, slots=1,
                                      receipts=1, ready_for_cutover=False))
        with self.assertRaisesRegex(ValueError, "Untrusted"):
            recovery.verify(raw, "0"*64, self.evidence, self.inbox, self.root, key=self.key)
        with self.assertRaisesRegex(ValueError, "handoff"):
            recovery.verify(raw, expected, dict(self.evidence, day="2026-12-17"), self.inbox, self.root, key=self.key)
        (self.inbox / sealed.name).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "spool"):
            recovery.verify(raw, expected, self.evidence, self.inbox, self.root, key=self.key)

    def test_decrypted_receipts_must_match_reservation(self):
        self.recipient()
        self.protect.side_effect = OSError("remote unavailable")
        with self.assertRaises(OSError):
            self.tick()
        sealed, = self.spool.glob("*.cms")
        frame = s.pi_stage.read(sealed, self.key)
        slot = json.loads(frame.split(b"\n", 2)[1])["slot"]
        recovery._check_frame(frame, self.jobs, slot, True)
        for modified in (frame.replace(b"eod US AAA", b"eod US BBB"), frame[:-1]+b"x",
                         frame+b"x", frame[:-1]):
            with self.assertRaises(ValueError):
                recovery._check_frame(modified, self.jobs, slot, True)
        first = frame.partition(b"\n")[2]
        end = first.index(b"\n") + 1 + 2
        partial = b'{"status":"stop"}\n' + first[:end]
        recovery._check_frame(partial, self.jobs, slot, False)
        with self.assertRaises(ValueError):
            recovery._check_frame(partial, self.jobs, slot, True)

    def test_capture_interrupted_delivery_cannot_clear_pending(self):
        self.recipient()
        self.protect.side_effect = OSError("remote unavailable")
        with self.assertRaises(OSError):
            self.tick()
        raw = recovery.capture(self.root, self.spool)
        report = recovery.verify(raw, s.digest(raw), self.evidence, self.spool, self.root, key=self.key)
        self.assertEqual(report, dict(cursor=0, pending=True, requested=3, slots=1,
                                      receipts=1, ready_for_cutover=False))
        with self.assertRaisesRegex(s.worker.c.Reject, "pending delivery"):
            self.tick()
        self.assertEqual(self.get.call_count, 4)

    @unittest.skipUnless(shutil.which("restic"), "requires local restic")
    def test_recover_from_local_vault_only(self):
        self.recipient()
        key = self.root / "offline-password"
        key.write_text("temporary local repository only")
        key.chmod(0o600)
        def client():
            return s.pi_vault._client(shutil.which("restic"), str(self.root/"vault"), key, [])
        writer = client()
        writer("init")
        pin = json.loads(writer("cat", "config"))["id"]
        proof = {}
        def simulate(path, **kwargs):
            proof.update(s.pi_vault._roundtrip(path, kwargs["expected_sha256"], pin, writer))
            # Keep this test repository ineligible for dispatch.
            raise OSError("simulated interruption before acknowledgement")
        self.protect.side_effect = simulate
        with self.assertRaisesRegex(OSError, "interruption"):
            self.tick()
        state = self.root / "checkpoint"
        state.mkdir(mode=0o700)
        raw = recovery.capture(self.root, self.spool)
        expected = s.digest(raw)
        sealed = s.pi_stage.stage(state, expected, raw, self.cert)
        journal = s.pi_vault._roundtrip(sealed, s.pi_vault._digest(sealed), pin, writer)
        reader = client()
        s.pi_vault._pin(pin, reader)
        for entry, dest in [(journal, self.inbox), (proof, self.inbox/"receipts")]:
            dest.mkdir(mode=0o700, exist_ok=True)
            reader("restore", entry["snapshot"], "--verify", "--target", str(dest))
            path = dest / entry["filename"]
            path.chmod(0o600)
            self.assertEqual(s.pi_vault._digest(path), entry["sha256"])
        restored = s.pi_stage.read(self.inbox / journal["filename"], self.key)
        report = recovery.verify(restored, expected, self.evidence, dest, self.inbox, key=self.key)
        self.assertEqual(report, dict(cursor=0, pending=True, requested=3, slots=1,
                                      receipts=1, ready_for_cutover=False))
        frame = s.pi_stage.read(dest / proof["filename"], self.key)
        self.assertEqual(json.loads(frame.partition(b"\n")[0]), dict(status="group", count=3))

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
        from quantlab import historian as h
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
