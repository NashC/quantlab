import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pi_vault as vault


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        spool = self.root / "spool"
        spool.mkdir(mode=0o700)
        self.sealed = spool / ("a"*64 + "." + "b"*64 + ".cms")
        self.sealed.write_bytes(b"opaque offline fixture")
        self.sealed.chmod(0o600)
        self.digest = hashlib.sha256(self.sealed.read_bytes()).hexdigest()

    @unittest.skipUnless(shutil.which("restic"), "requires local restic")
    def test_offline_roundtrip_is_never_production_proof(self):
        result = vault._rehearse(self.sealed, self.root / "temp")
        self.assertTrue(result["restored"])
        self.assertTrue(result["rehearsal"])
        self.assertFalse(result["verified"])
        self.assertEqual(result["sha256"], self.digest)
        self.assertEqual(result["filename"], self.sealed.name)
        self.assertEqual(list((self.root / "temp").iterdir()), [])

    def test_local_destinations_rejected_before_network(self):
        with patch.object(vault.subprocess, "run") as run:
            for location in ("sftp:nash@pi5.local:/backup", "sftp:nash@127.0.0.1:/backup",
                             "sftp:nash@224.0.0.1:/backup", "/mnt/vault"):
                with self.assertRaises(ValueError):
                    vault.protect(self.sealed, repository=location, password_file=self.root / "absent",
                                  identity_file=self.root / "id", expected_sha256=self.digest, repository_id="a"*64)
            run.assert_not_called()

    def test_reject_wrong_repository_and_input(self):
        run = Mock(return_value=b'{"id":"other"}')
        with self.assertRaisesRegex(ValueError, "receipt"):
            vault._roundtrip(self.sealed, "0"*64, "a"*64, run)
        run.assert_not_called()
        with self.assertRaisesRegex(ValueError, "repository"):
            vault._roundtrip(self.sealed, self.digest, "a"*64, run)
        run.assert_called_once_with("cat", "config")

    def test_restic_success_with_bad_bytes_gives_no_proof(self):
        def run(*args, **kwargs):
            if args[0] == "cat":
                return '{"id":"' + "a"*64 + '"}'
            if args[0] == "backup":
                return '{"message_type":"summary","snapshot_id":"' + "b"*64 + '"}'
            self.assertEqual(args[:3], ("restore", "b"*64, "--verify"))
            (Path(args[-1]) / (self.sealed.name)).write_bytes(b"x"*self.sealed.stat().st_size)
        with self.assertRaisesRegex(ValueError, "differs"):
            vault._roundtrip(self.sealed, self.digest, "a"*64, run)
        self.assertEqual(vault._digest(self.sealed), self.digest)

    def test_preflight_authenticates_before_dispatch(self):
        run = Mock(return_value=b'{"id":"changed"}')
        with patch.object(vault, "_remote", return_value=[]), patch.object(vault, "_client", return_value=run):
            with self.assertRaisesRegex(ValueError, "repository"):
                vault.preflight(identity_file=self.root / "id", repository="fixture", repository_id="a"*64, password_file=self.root / "key")
        run.assert_called_once_with("cat", "config")

    def test_same_host_pin_fails_closed(self):
        key = self.root / "key"
        hosts = self.root / "key.known_hosts"
        identity = self.root / "identity"
        for path in (key, hosts, identity):
            path.touch(mode=0o600)
        with patch.object(Path, "read_text", side_effect=["8.8.8.8 ssh-ed25519 same", "ssh-ed25519 same pi"]):
            with self.assertRaisesRegex(ValueError, "differ"):
                vault._remote("sftp:user@8.8.8.8:/private", key, identity)

    def test_lan_requires_separate_identity_and_pinned_host(self):
        password, identity, hosts = (self.root / name for name in ("password", "id", "password.known_hosts"))
        for path in (password, identity, hosts):
            path.touch(mode=0o600)
        repo = "sftp:nas@10.0.0.20:/quantlab"
        with self.assertRaisesRegex(ValueError, "dedicated"):
            vault._remote(repo, password, password)
        with patch.object(Path, "read_text", side_effect=["10.0.0.20 ssh-ed25519 nas", "ssh-ed25519 local pi"]):
            options = vault._remote(repo, password, identity)
            self.assertIn("-oStrictHostKeyChecking=yes", options[1])
            self.assertIn("-oIdentityAgent=none", options[1])
            self.assertIn(str(identity), options[1])
