"""Offline throwaway recipients. Never inspect the live queues or credentials."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pi_stage as stage


class StageTests(unittest.TestCase):
    frame = b'{"status":"group"}\n\x00\xffprivate test payload'
    batch = "a"*64

    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.cert, cls.key = root/"cert.pem", root/"key.pem"
        subprocess.run([stage.OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=offline", "-keyout", str(cls.key),
                        "-out", str(cls.cert)], capture_output=True, check=True)
        cls.key.chmod(0o600)
        cls.cert.chmod(0o600)

    def setUp(self):
        self.source, self.inbox = [
            Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() for _ in range(2)]
        self.disk = self.enterContext(patch.object(stage.shutil, "disk_usage"))
        self.disk.return_value.free = 100*stage.GIB

    def seal(self):
        return stage.stage(self.source, self.batch, self.frame, self.cert)

    def test_transfer_restart_and_original_retention(self):
        stage.preflight(self.source)
        path = self.seal()
        self.assertNotIn(self.frame, path.read_bytes())
        self.assertEqual(stage.inventory(self.source), {self.batch: path})
        copy = stage.sync(path, self.inbox, self.key)
        self.assertEqual(copy, stage.sync(path, self.inbox, self.key))
        self.assertEqual(path.read_bytes(), copy.read_bytes())
        self.assertEqual(stage.read(copy, self.key), self.frame)
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(ValueError, "already staged"):
            self.seal()

    def test_bad_wire_relabelled_and_forged_checksum(self):
        path = self.seal()
        wire = stage.send(path)
        blob = wire[65:-1] + bytes([wire[-1] ^ 1])
        corrupt = hashlib.sha256(blob).hexdigest().encode() + b"\n" + blob
        for name, data in [(path.name, wire[:-1]), (path.name, corrupt),
                           ("b"+path.name[1:], wire), ("../"+path.name, wire)]:
            with self.assertRaises(ValueError):
                stage.receive(name, data, self.inbox, self.key)
        self.assertEqual(stage.inventory(self.inbox), {})

    def test_storage_reserves_and_crash_residue(self):
        self.disk.return_value.free = 52*stage.GIB
        with self.assertRaisesRegex(ValueError, "floor"):
            stage.preflight(self.source, stage.GIB)
        with patch.object(stage, "CAP", stage.MAX_FILE-1):
            with self.assertRaisesRegex(ValueError, "cap"):
                stage.preflight(self.source)
        with patch.object(stage.os, "link", side_effect=OSError):
            with self.assertRaises(OSError):
                self.seal()
        self.assertFalse(list(self.source.iterdir()))
        (self.source/".pending-x").touch(mode=0o600)
        with self.assertRaisesRegex(ValueError, "interrupted"):
            stage.preflight(self.source)

    def test_refuse_nonprivate_and_symlink(self):
        path = self.seal()
        alias = self.inbox/path.name
        alias.symlink_to(path)
        with self.assertRaises(ValueError):
            stage.sync(path, self.inbox, self.key)
        with self.assertRaises(ValueError):
            stage.read(alias, self.key)
        self.source.chmod(0o755)
        with self.assertRaises(ValueError):
            stage.preflight(self.source)

    def test_ssh_pull_replay_and_corrupt_inventory(self):
        path = self.seal()
        script = "/opt/quantlab/pi_stage.py"
        run = subprocess.run
        def ssh(argv, **options):
            if argv[0] != stage.SSH[0]:
                return run(argv, **options)
            self.assertEqual(argv[:-2], [*stage.SSH, script])
            return run([stage.sys.executable, "-I", "-B", stage.__file__, *argv[-2:]], **options)
        def pull():
            return stage.pull(script, str(self.source), self.inbox, self.key, 1)
        with patch.object(stage.subprocess, "run", side_effect=ssh):
            self.assertEqual(pull(), dict(verified=1, copied=1))
            self.assertEqual(pull(), dict(verified=1, copied=0))
            (self.inbox/path.name).write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "differs"):
                pull()

    def test_untrusted_paths_rejected_before_ssh(self):
        with patch.object(stage.subprocess, "run") as run:
            for path in ("/tmp/a;ls", "/tmp/../other", "/tmp/foo$(bar)", "remote:path"):
                with self.assertRaises(ValueError):
                    stage.pull("/opt/pi_stage.py", path, self.inbox, self.key, 0)
            run.assert_not_called()

    def test_rollback_cannot_refresh_gate(self):
        stage.sync(self.seal(), self.inbox, self.key)
        with self.assertRaisesRegex(ValueError, "lost an accepted"):
            stage.pull_inventory(lambda *_: b"{}", "/", self.inbox, self.key, 0)
