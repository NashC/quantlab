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
        self.package, self.handoff = self.folders
        folder = self.package / "inputs" / ("a"*64)
        folder.mkdir(parents=True)
        paths = ["original.json", "d5.json", *(str(path.relative_to(self.package)) for path in
                 (folder/"manifest.json", folder/"dataset.json", folder/"quality.json.gz"))]
        plan = dict(research_authorized=False, state="EXPLORATORY", configuration_and_results_match=True,
                    old_bundle_sha256="a"*64, original_receipt=paths[0], d5_receipt=paths[1],
                    files={name: digest(str(i).encode()) for i, name in enumerate(paths)},
                    handoff_name=self.handoff.name, attempts=["a"*7, "b"*7])
        for i, name in enumerate(paths + ["verification.json"]):
            (self.package / str(i)).rename(self.package / name)
        manifest = self.package / "verification.json"
        manifest.write_text(json.dumps(plan))
        manifest.chmod(0o600)
        self.pin = digest(manifest.read_bytes())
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
                replay._recover(self.package, self.pin)
            self.save()
            (self.package / "d5.json").write_text("revised")
            with self.assertRaisesRegex(ValueError, "does not cover"):
                replay._recover(self.package, self.pin)
            (self.package / "d5.json").write_text("1")
            self.authority.popitem()
            self.save()
            with self.assertRaisesRegex(ValueError, "does not cover"):
                replay._recover(self.package, self.pin)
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
        with patch.object(replay, "_restore_size", return_value=10), patch.object(b, "inventory"), \
                patch.object(b, "restic", side_effect=damaged), \
                patch.object(replay, "_compare") as compare, self.assertRaisesRegex(ValueError, "Restored files"):
            replay._recover(self.package, self.pin)
        compare.assert_not_called()

    def test_vault_requires_the_independent_pin_before_any_read(self):
        with patch.object(b, "restic") as read, self.assertRaisesRegex(ValueError, "absent or changed"):
            replay._recover(self.package, "f"*64, vault_only=True)
        read.assert_not_called()

    def test_reject_unsafe_or_incomplete_listing(self):
        for entry in [dict(type="symlink"), dict(type="file", path=str(self.package / "a"), size=12)]:
            with patch.object(b, "restic", return_value=json.dumps(entry).encode()), self.assertRaises(ValueError):
                replay._restore_size("snapshot", self.folders, self.authority)

    def test_dirty_or_changed_verifier_cannot_publish_a_proof(self):
        with patch.object(replay, "_provenance", return_value=dict(dirty=True)), \
                self.assertRaisesRegex(ValueError, "clean checkout"):
            replay.verify(self.package, self.pin, False)
        with patch.object(replay, "_provenance", side_effect=[dict(dirty=False), dict(dirty=True)]), \
                patch.object(replay, "_compare", return_value={}), self.assertRaisesRegex(ValueError, "changed"):
            replay.verify(self.package, self.pin, False)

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
            proof = replay._recover(self.package, self.pin)
        self.assertEqual(proof["restored_files"], 10)
        self.assertEqual(proof["snapshot"], self.checkpoint["snapshot"])
        self.assertFalse(checked.call_args.args[0].exists())
        with patch.object(replay, "_compare", side_effect=ValueError("mismatch")), \
                self.assertRaisesRegex(ValueError, "mismatch"):
            replay._recover(self.package, self.pin)
        self.assertTrue(proof["live_files_checked"])
        # Only the disposable test packages disappear. Recover both using the vault and external pin.
        for folder in self.folders:
            shutil.rmtree(folder)
        with patch.object(replay, "_compare", side_effect=compare):
            recovered = replay._recover(self.package, self.pin, vault_only=True)
        self.assertFalse(recovered["live_files_checked"])
        self.assertEqual(recovered["inventory_sha256"], proof["inventory_sha256"])
        self.assertFalse(any(folder.exists() for folder in self.folders))
        self.assertFalse(list(b.BASE.glob("explore-restore-*")))
