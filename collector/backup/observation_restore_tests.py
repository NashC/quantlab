"""P21 snapshot selection and replay isolation with a simulated vault."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit_observation as audit
from quantlab.codec import digest, json_bytes
from quantlab.records import record


class ObservationRestoreTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.multiple(audit.b, HOME=home, BASE=home, LAB=home / ".quantlab"))
        self.docs, self.keys = {}, {}

        def add(doc):
            sha = digest(json_bytes(doc))
            self.docs[sha] = doc
            return sha

        for rule in ("momentum", "volatility"):
            self.keys[rule] = add(dict(rule=rule, plan_sha256=add([rule, 1]),
                                       deliveries_sha256=add([rule, 2]), cases={}))
        package = audit.package_path(self.keys)
        self.folder = package
        self.prefix = package.relative_to(home)
        self.cp = dict(snapshot="retained", restored="then", authority={
            str(self.prefix / (key + ".json")): key for key in self.docs})
        self.check = self.enterContext(patch.object(audit, "_checkpoint", return_value=self.cp))
        self.enterContext(patch.object(audit.b, "inventory"))
        self.enterContext(patch.object(audit, "_restore_size", return_value=3000))
        self.enterContext(patch.object(audit.observation_report, "render", return_value="synthetic"))
        self.enterContext(patch.object(audit.exercise, "replay", side_effect=lambda f, k: self.docs[k]))
        self.omit = None

        def restic(repo, action, snapshot, *args):
            self.assertEqual((repo, action, snapshot), ("research", "restore", "retained"))
            self.assertIn("--verify", args)
            self.target = Path(args[args.index("--target") + 1])
            for key, obj in self.docs.items():
                if key != self.omit:
                    record(self.target / package.relative_to("/") / (key + ".json"), obj)

        self.vault = self.enterContext(patch.object(audit.b, "restic", side_effect=restic))

    def test_isolated_restore_without_library(self):
        self.assertFalse(self.folder.exists())
        proof = audit.restore(self.keys)
        self.assertEqual(proof["files"], 6)
        self.assertEqual(proof["state"], "RESTORE_VERIFIED")
        self.assertEqual(set(proof["reports"]), set(self.keys))
        self.assertFalse(self.target.exists())
        self.assertFalse(self.folder.exists())

    def test_missing_vault_file_never_uses_local_copy(self):
        self.omit = self.keys["momentum"]
        record(self.folder / (self.omit + ".json"), self.docs[self.omit])
        with self.assertRaisesRegex(ValueError, "inventory differs"):
            audit.restore(self.keys)
        self.assertFalse(self.target.exists())

    def test_changed_snapshot_and_swapped_rule_are_rejected(self):
        self.check.side_effect = [self.cp, dict(self.cp, snapshot="next")]
        with self.assertRaisesRegex(ValueError, "checkpoint changed"):
            audit.restore(self.keys)
        swapped = dict(zip(self.keys, reversed(list(self.keys.values())), strict=True))
        with self.assertRaisesRegex(ValueError, "Wrong rehearsal"):
            audit.verify(audit.b.HOME, swapped)

    def test_untrusted_or_incomplete_inventory_cannot_start_restore(self):
        with self.assertRaises(ValueError):
            audit.restore(dict(self.keys, momentum="../other"))
        self.cp["authority"].popitem()
        with self.assertRaisesRegex(ValueError, "exact rehearsal"):
            audit.restore(self.keys)
        self.vault.assert_not_called()
