"""A local encrypted vault with two toy packages and one unrelated file. No SSH."""

import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import audit_exploration as replay
from quantlab.codec import digest

b = replay.b


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        home, base = root / "home", root / "backup"
        base.mkdir()
        lab = home / ".quantlab"
        self.folders = [lab / "recovery" / name for name in ("comparison", "handoff")]
        for folder, count in zip(self.folders, (6, 4), strict=True):
            folder.mkdir(parents=True)
            for i in range(count):
                (folder / str(i)).write_text(str(i))
        (lab / "unrelated").write_text("excluded")
        self.enterContext(patch.multiple(b, BASE=base, HOME=home, LAB=lab))
        self.authority = b.manifest(home, self.folders)
        self.checkpoint = dict(snapshot="a"*64, protection_version=b.PROTECTION_VERSION,
                               authority=self.authority, digest=b.fingerprint(self.authority),
                               restored=b.stamp(), files=10)
        self.status = self.enterContext(patch.object(replay, "_backup_status"))
        self.save()

    def save(self):
        self.checkpoint["research_checksum"] = b.research_checksum(self.checkpoint)
        b.save(b.BASE / "research.json", self.checkpoint)
        self.status.return_value = dict(research=dict(snapshot=self.checkpoint["snapshot"]))

    def test_missing_coverage_wrong_digest_or_changed_live_files_stop_before_vault(self):
        with patch.object(b, "inventory") as vault:
            b.save(b.BASE / "research.json", dict(self.checkpoint, research_checksum="f"*64))
            with self.assertRaisesRegex(ValueError, "Invalid research"):
                replay._recover(self.folders, "example")
            self.save()
            (self.folders[0] / "1").write_text("revised")
            with self.assertRaisesRegex(ValueError, "does not cover"):
                replay._recover(self.folders, "example")
            (self.folders[0] / "1").write_text("1")
            self.authority.popitem()
            self.save()
            with self.assertRaisesRegex(ValueError, "does not cover"):
                replay._recover(self.folders, "example")
            vault.assert_not_called()

    def test_reject_paths_and_untrusted_package_before_loading(self):
        with self.assertRaises(ValueError):
            replay._name("../handoff")
        file = self.folders[0] / "verification.json"
        file.write_bytes(b"{}")
        file.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "original attempt log"):
            replay._plan(self.folders[0], digest(b"different"))

    def test_restore_with_missing_or_changed_file_never_scores(self):
        def damaged(name, command, *args):
            target = Path(args[args.index("--target")+1])
            for folder in self.folders:
                shutil.copytree(folder, target / folder.relative_to("/"))
            (target / self.folders[1].relative_to("/") / "2").write_text("different")
        with patch.object(b, "inventory"), patch.object(b, "restic", side_effect=damaged), \
                patch.object(replay, "_compare") as compare, self.assertRaisesRegex(ValueError, "Restored files"):
            replay._recover(self.folders, "sample")
        compare.assert_not_called()

    @unittest.skipUnless(shutil.which("restic"), "optional local Restic binary")
    def test_restores_only_two_selected_folders_and_removes_temporary_tree(self):
        password = b.BASE / "test-password"
        password.write_text(os.urandom(32).hex())
        password.chmod(0o600)
        args = [shutil.which("restic"), "--no-cache", "-r", str(b.BASE/"test-vault"),
                "--password-file", str(password)]

        def local(name, command, *options):
            self.assertEqual(name, "research")
            return b.run([*args, command, *options])

        self.enterContext(patch.object(b, "restic", side_effect=local))
        local("research", "init")
        local("research", "backup", "--tag", "quantlab-"+self.checkpoint["digest"], str(b.LAB))
        self.checkpoint["snapshot"] = json.loads(local("research", "snapshots", "--json"))[0]["id"]
        self.save()

        def compare(package, handoff, pin):
            self.assertTrue(package.is_relative_to(b.BASE))
            self.assertTrue(handoff.is_relative_to(b.BASE))
            self.assertFalse((package.parent.parent / "unrelated").exists())
            return dict(test=True)

        with patch.object(replay, "_compare", side_effect=compare) as checked:
            proof = replay._recover(self.folders, "test")
        self.assertEqual(proof["restored_files"], 10)
        self.assertEqual(proof["snapshot"], self.checkpoint["snapshot"])
        self.assertFalse(checked.call_args.args[0].exists())
        with patch.object(replay, "_compare", side_effect=ValueError("mismatch")), \
                self.assertRaisesRegex(ValueError, "mismatch"):
            replay._recover(self.folders, "test")
        self.assertFalse(list(b.BASE.glob("explore-restore-*")))
