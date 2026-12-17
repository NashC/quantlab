"""Enforce private package selection before invoking the study replay."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit_studies as audit
from quantlab.records import record

b = audit.b


class StudyRecoveryTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.multiple(b, HOME=home, BASE=home, LAB=home / ".quantlab"))
        library = self.library = home / "library"
        library.mkdir(mode=0o700)
        packet = library / "studies"
        run = audit.batch._put(library / "runs", dict(synthetic=True))
        pin = "a"*64
        for name in ("manifest.json", "dataset.json", "quality.json.gz"):
            record(library / "pins" / pin / name, dict(placeholder=True))
        screen = audit.batch._put(packet, dict(studies=dict(a=dict(bundle_sha256=pin), b=dict(bundle_sha256=None))))
        self.key = audit.batch._put(packet, dict(readiness_sha256=screen, results=dict(a=dict(id=run))))
        self.package = b.LAB / "recovery" / ("p18-" + self.key)
        self.package.parent.mkdir(parents=True)
        self.replay = self.enterContext(patch.object(audit.batch, "replay", return_value={"results": {"a": {}}}))

    def test_only_anchored_files_are_copied(self):
        record(self.library / "runs" / "other.json", {})
        proof = audit.prepare(self.library, self.package, self.key)
        self.assertEqual(proof["files"], 6)
        self.assertFalse((self.package / "runs" / "other.json").exists())
        for path in [self.package, *self.package.rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual(proof, audit.prepare(self.library, self.package, self.key))
        record(self.package / "unexpected", {})
        with self.assertRaisesRegex(ValueError, "Unexpected recovery"):
            audit.prepare(self.library, self.package, self.key)

    def test_reject_unanchored_replacement_before_archive_access(self):
        with patch.object(audit, "_checkpoint", return_value={"authority": {}}), patch.object(b, "inventory") as vault:
            with self.assertRaisesRegex(ValueError, "not in verified"):
                audit.restore(self.package, self.key)
        vault.assert_not_called()
        self.replay.assert_not_called()

    def test_replay_failure_never_publishes(self):
        self.replay.side_effect = ValueError("ledger mismatch")
        with self.assertRaisesRegex(ValueError, "ledger mismatch"):
            audit.prepare(self.library, self.package, self.key)
        self.assertFalse(self.package.exists())
