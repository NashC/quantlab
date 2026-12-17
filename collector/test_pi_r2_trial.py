import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pi_r2_trial as r2


class TrialTests(unittest.TestCase):
    account = "a" * 32
    keys = ("x" * 32, "y" * 64)
    password = "p" * 32
    pin = "d" * 64

    def setUp(self):
        self.enterContext(patch.object(r2.shutil, "which", return_value="/usr/bin/restic"))
        self.run_mock = self.enterContext(patch.object(subprocess, "run"))

    def test_trial_is_isolated(self):
        commands = []
        payload = name = None

        def fake(argv, *, env, stdin, **kwargs):
            nonlocal payload, name
            self.assertEqual(env["AWS_SECRET_ACCESS_KEY"], self.keys[1])
            self.assertNotIn("HTTPS_PROXY", env)
            for secret in (*self.keys, self.password):
                self.assertNotIn(secret, str(argv))
            self.assertIn("s3.storage-class=STANDARD", argv)
            self.assertEqual(Path(argv[5]).read_text(), self.password)
            cmd = argv[12]
            commands.append(cmd)
            output = {}
            if cmd == "cat":
                output = {"id": self.pin}
            elif cmd == "backup":
                payload = stdin.read()
                name = argv[argv.index("--stdin-filename")+1]
                output = {"message_type": "summary", "snapshot_id": "b"*64}
            elif cmd == "restore":
                (Path(argv[-1]) / name).write_bytes(payload)
            return subprocess.CompletedProcess(argv, 0, json.dumps(output).encode())

        self.run_mock.side_effect = fake
        with patch.dict(os.environ, HTTPS_PROXY="untrusted"):
            result = r2.trial(self.account, self.keys, self.password, initialize=True)
        self.assertEqual(commands, ["init", "cat", "cat", "backup", "restore"])
        self.assertTrue(result["restored"] and result["rehearsal"])
        self.assertFalse(result["verified"])
        self.assertFalse(Path(self.run_mock.call_args.args[0][5]).exists())

    def test_pin_mismatch_stops_before_backup(self):
        self.run_mock.return_value = subprocess.CompletedProcess([], 0, b'{"id":"wrong"}')
        with self.assertRaisesRegex(ValueError, "repository"):
            r2.trial(self.account, self.keys, self.password, pin=self.pin)
        self.assertEqual(self.run_mock.call_count, 1)

    def test_invalid_target_or_mode_never_connects(self):
        for account, init in [(self.account + ".invalid", False), (self.account, True)]:
            with self.assertRaises(ValueError):
                r2.trial(account, self.keys, self.password, initialize=init, pin=self.pin)
        self.run_mock.assert_not_called()

    def test_credentials_and_restore_mode_fail_before_network(self):
        for keys, password in [(self.keys, self.keys[1]), (self.keys, self.password + " "),
                               ((self.keys[0],)*2, self.password)]:
            with self.assertRaises(ValueError):
                r2.trial(self.account, keys, password, initialize=True)
        with self.assertRaises(ValueError):
            r2.trial(self.account, self.keys, self.password, initialize=True, restore=(self.pin, self.pin))
        with self.assertRaises(ValueError):
            r2.trial(self.account, self.keys, self.password, pin=self.pin, restore=("latest", self.pin))
        self.run_mock.assert_not_called()

    def test_read_only_recovery_checks_exact_payload_and_never_writes(self):
        data = r2.PREFIX + b"x"*1024
        expected = hashlib.sha256(data).hexdigest()
        snapshot = "e"*64
        def fake(argv, **kwargs):
            self.assertEqual(argv[12], "--no-lock")
            self.assertIn(argv[13], ("cat", "dump"))
            if argv[13] == "dump":
                self.assertEqual(argv[-2:], [snapshot, f"/{expected}.{expected}.cms"])
                return subprocess.CompletedProcess(argv, 0, data)
            return subprocess.CompletedProcess(argv, 0, json.dumps({"id": self.pin}).encode())
        self.run_mock.side_effect = fake
        def run():
            return r2.trial(self.account, self.keys, self.password, pin=self.pin, restore=(snapshot, expected))
        self.assertTrue(run()["restored"])
        data = data[:-1] + b"y"
        with self.assertRaisesRegex(ValueError, "differs"):
            run()


@unittest.skipUnless(shutil.which("restic"), "requires local restic")
class RecoveryTests(unittest.TestCase):
    def test_real_offline_restic_second_client(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            key = root / "key"
            key.write_text(os.urandom(32).hex())
            key.chmod(0o600)
            def client():
                return r2.vault._client(shutil.which("restic"), str(root / "repo"), key, [])
            writer = client()
            writer("init")
            pin = json.loads(writer("cat", "config"))["id"]
            payload = r2.PREFIX + os.urandom(1024)
            expected = hashlib.sha256(payload).hexdigest()
            spool = root / "spool"
            spool.mkdir(mode=0o700)
            sample = spool / f"{expected}.{expected}.cms"
            sample.write_bytes(payload)
            sample.chmod(0o600)
            proof = r2.vault._roundtrip(sample, expected, pin, writer)
            sample.unlink()
            report = r2.recover(client(), pin, proof["snapshot"], expected)
            self.assertTrue(report["restored"])
            self.assertFalse(report["verified"])
