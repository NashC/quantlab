"""Selective encrypted trial restore, including failures before a replay can be trusted."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit_strategy as audit
from quantlab.codec import digest, json_bytes
from quantlab.records import record


class StrategyRestoreTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.multiple(audit.b, HOME=home, BASE=home, LAB=home / ".quantlab"))
        self.files = {}

        def put(data):
            raw = json_bytes(data)
            self.files[digest(raw)] = raw
            return digest(raw)

        source = {"schema": 1}
        packet = put(source)
        self.plan = put(dict(policy=dict(source_sha256=packet), creator=dict(commit="original")))
        self.result = dict(source_sha256=packet, decisions=[{}], folds=[{}], rule="momentum",
                           ledgers=dict(strategy=[{}], benchmark=[{}]))
        self.key = put(dict(plan_sha256=self.plan, result=self.result))
        name = Path("studies") / (packet + ".json")
        prefix = Path(".quantlab/recovery") / ("p18-" + packet)
        self.checkpoint = dict(snapshot="snapshot", restored="then", authority={str(prefix / name): packet})
        self.check = self.enterContext(patch.object(audit, "_checkpoint", return_value=self.checkpoint))
        self.enterContext(patch.object(audit.b, "inventory"))
        self.enterContext(patch.object(audit, "paths", return_value={name}))
        self.enterContext(patch.object(audit.strategy_report, "render", return_value="verified page"))

        def restic(repo, command, snapshot, *args):
            self.assertEqual((repo, snapshot), ("research", "snapshot"))
            if command == "dump":
                return self.files[Path(args[0]).stem]
            self.assertEqual(command, "restore")
            self.assertIn("--verify", args)
            target = Path(args[args.index("--target") + 1])
            self.restored = target
            record(target / home.relative_to("/") / prefix / name, source)

        self.vault = self.enterContext(patch.object(audit.b, "restic", side_effect=restic))
        self.sizes = self.enterContext(patch.object(audit, "_restore_size",
            side_effect=lambda snapshot, folders, expected: sum(len(self.files[v]) for v in expected.values())))
        self.replay = self.enterContext(patch.object(audit.explore_strategy, "replay",
                                                   return_value=(self.plan, self.result)))

    def test_works_without_live_library(self):
        proof = audit.restore(self.key)
        self.assertEqual(proof["state"], "RESTORE_VERIFIED")
        self.assertEqual(proof["files"], 3)
        self.assertEqual(proof["result_sha256"], self.key)
        self.assertEqual(self.vault.call_count, 3)
        self.assertFalse(self.restored.exists())

    def test_missing_packet_or_changed_plan(self):
        self.checkpoint["authority"] = {}
        with self.assertRaisesRegex(ValueError, "Missing protected"):
            audit.restore(self.key)
        raw = self.files[self.plan]
        self.files[self.plan] = raw.replace(b"original", b"tampered")
        with self.assertRaisesRegex(ValueError, "checksum"):
            audit.restore(self.key)
        self.replay.assert_not_called()

    def test_unsafe_id_and_size_are_rejected_before_read(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            audit.restore("../x")
        self.sizes.side_effect = None
        self.sizes.return_value = (64 << 20) + 1
        with self.assertRaisesRegex(ValueError, "size"):
            audit.restore(self.key)
        self.vault.assert_not_called()

    def test_no_proof_after_checkpoint_change_or_bad_replay(self):
        self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="other")]
        with self.assertRaisesRegex(ValueError, "snapshot changed"):
            audit.restore(self.key)
        self.check.side_effect = None
        self.replay.side_effect = ValueError("ledger mismatch")
        with self.assertRaisesRegex(ValueError, "ledger mismatch"):
            audit.restore(self.key)
        self.assertFalse(self.restored.exists())
