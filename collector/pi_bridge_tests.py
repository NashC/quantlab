import json
import plistlib
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pi_bridge
import pi_mac
import pi_runner
import pi_scheduler
import pi_stage


class BridgeTests(unittest.TestCase):
    def test_signed_sync_and_expiry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            inbox, spool = root/"inbox", root/"stage"
            for folder in (inbox, spool):
                folder.mkdir(mode=0o700)
            key, cert, signer, public = [root/n for n in ("key", "cert", "signer", "public")]
            for cmd in (["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                         "-subj", "/CN=offline", "-keyout", str(key), "-out", str(cert)],
                        ["genrsa", "-out", str(signer), "2048"],
                        ["rsa", "-in", str(signer), "-pubout", "-out", str(public)]):
                subprocess.run([pi_stage.OPENSSL, *cmd], check=True, capture_output=True)
            pi_stage.stage(spool, "a"*64, b"offline", cert)
            gate = root/"gate"
            config = dict(spool=spool, gate=gate, mac_signer=public)
            now = datetime(2026, 12, 16, 1, 42, tzinfo=UTC)
            checks = dict.fromkeys(("collector", "research"), dict(checked=now.isoformat()))
            def exchange(request):
                return pi_bridge.serve(config, request)
            epoch = "b"*64
            with patch.object(pi_mac.h, "now", return_value=now), patch.object(pi_mac.h, "space"), \
                    patch.object(pi_mac.h, "capacity", return_value=dict(restore_bytes=0)), \
                    patch.object(pi_mac.h, "_backup_status", return_value=checks), \
                    patch.object(pi_runner, "pinned"), patch.object(pi_mac, "exchange", side_effect=exchange):
                self.assertEqual(pi_mac.sync(epoch, inbox, key, signer)["copied"], 1)
                self.assertEqual(pi_mac.sync(epoch, inbox, key, signer)["copied"], 0)
            proof = pi_runner.attestation(public, gate.read_bytes())
            pi_scheduler.ready(proof, epoch, now+timedelta(minutes=52))
            with self.assertRaises(ValueError):
                pi_scheduler.ready(proof, epoch, now+timedelta(minutes=53))
            with self.assertRaises(ValueError):
                pi_scheduler.ready(proof, "c"*64, now)
            altered = json.loads(gate.read_bytes())
            altered["payload"] = "e30="
            with self.assertRaises(subprocess.CalledProcessError):
                pi_runner.attestation(public, json.dumps(altered))
            with self.assertRaises(ValueError):
                exchange(dict(action="send", name="../key"))

    def test_sync_template_separates_keys_and_has_no_activation(self):
        args = [Path("/python"), Path("/pi_mac.py"), "b"*64, Path("/inbox"), Path("/key")]
        config = plistlib.loads(pi_mac.sync_agent(*args, Path("/signer")))
        self.assertEqual(config["StartInterval"], 120)
        self.assertEqual(config["ProgramArguments"][-2:], ["/key", "/signer"])
        with self.assertRaises(ValueError):
            pi_mac.sync_agent(*args, Path("/key"))
