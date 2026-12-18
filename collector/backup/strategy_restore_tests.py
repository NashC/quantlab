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

        self.put = put
        source = {"schema": 1}
        packet = self.packet = put(source)
        self.plan = put(dict(policy=dict(source_sha256=packet, rule="momentum"), creator=dict(commit="original")))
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

    def comparison(self, other=None):
        self.vol_plan = self.put(dict(policy=dict(source_sha256=other or self.packet, rule="volatility")))
        self.vol = self.put(dict(plan_sha256=self.vol_plan, result=dict(source_sha256=other or self.packet)))
        frozen = self.put(dict(source_sha256=self.packet, creator=dict(commit="trial"),
                               momentum_sha256=self.key, volatility_plan_sha256=self.vol_plan))
        rules = dict(momentum=dict(trial_sha256=self.key), volatility=dict(trial_sha256=self.vol))
        return self.put(dict(plan_sha256=frozen, result=dict(source_sha256=self.packet, rules=rules)))

    def test_robustness_requires_both_trials_from_the_same_source(self):
        with patch.object(audit, "_comparison_proof") as replay:
            with self.assertRaisesRegex(ValueError, "Trial differs"):
                audit.restore(self.comparison("d" * 64), robustness=True)
            key = self.comparison()
            self.files[self.vol_plan] = self.files[self.vol_plan] + b" "
            with self.assertRaisesRegex(ValueError, "checksum"):
                audit.restore(key, robustness=True)
            replay.assert_not_called()

    def test_restores_six_linked_files_without_live_fallback(self):
        key = self.comparison()

        def inspect(root, identifier):
            self.assertEqual(key, identifier)
            self.assertEqual(root.relative_to(self.restored).parts[-1], "p18-" + self.packet)
            self.assertEqual({p.stem for p in (root / "strategies").glob("*.json")},
                             {self.plan, self.key, self.vol, self.vol_plan})
            self.assertEqual(len(list((root / "robustness").glob("*.json"))), 2)
            return dict(comparisons=22)

        with patch.object(audit, "_comparison_proof", side_effect=inspect):
            proof = audit.restore(key, robustness=True)
        self.assertEqual((proof["files"], proof["original_revision"]), (7, "trial"))
        self.assertFalse(self.restored.exists())

    def test_missing_remote_file_is_not_replaced_by_a_live_copy(self):
        key = self.comparison()
        path = audit.b.LAB / "history/exploration-p17/strategies" / (self.vol + ".json")
        path.parent.mkdir(parents=True)
        path.write_bytes(self.files[self.vol])
        self.sizes.side_effect = lambda snap, folders, expected: 0 if folders[0] == path else sum(
            len(self.files[v]) for v in expected.values())
        with self.assertRaisesRegex(ValueError, "size"):
            audit.restore(key, robustness=True)
        self.assertFalse(hasattr(self, "restored"))

    def forecast(self, *, wrong=False):
        pin = self.comparison()
        vol = self.key if wrong else self.vol
        policy = dict(robustness_sha256=pin, volatility_sha256=vol, original=dict(source_sha256=self.packet))
        self.forecast_plan = self.put(dict(policy=policy, creator=dict(commit="p22")))
        body = dict(robustness_sha256=pin, volatility_sha256=vol, source_sha256=self.packet)
        return self.put(dict(plan_sha256=self.forecast_plan, result=body))

    def test_forecast_restores_four_result_plan_pairs_from_one_snapshot(self):
        key = self.forecast()

        def inspect(root, identifier):
            self.assertEqual(key, identifier)
            self.assertTrue(root.is_relative_to(self.restored))
            self.assertEqual({p.stem for p in (root / "forecasts").glob("*.json")}, {key, self.forecast_plan})
            self.assertEqual(len(list((root / "strategies").glob("*.json"))), 4)
            self.assertEqual(len(list((root / "robustness").glob("*.json"))), 2)
            return dict(completed_windows=107)

        with patch.object(audit, "_forecast_proof", side_effect=inspect):
            proof = audit.restore(key, forecast=True)
        self.assertEqual((proof["files"], proof["original_revision"]), (9, "p22"))
        self.assertFalse(self.restored.exists())

    def test_forecast_rejects_missing_plan_and_substituted_strategy(self):
        with self.assertRaisesRegex(ValueError, "restored comparison"):
            audit.restore(self.forecast(wrong=True), forecast=True)
        key = self.forecast()
        path = audit.b.LAB / "history/exploration-p17/forecasts" / (self.forecast_plan + ".json")
        path.parent.mkdir(parents=True)
        path.write_bytes(self.files[self.forecast_plan])
        self.sizes.side_effect = lambda snap, folders, expected: 0 if folders[0] == path else sum(
            len(self.files[v]) for v in expected.values())
        with self.assertRaisesRegex(ValueError, "size"):
            audit.restore(key, forecast=True)
        self.assertFalse(hasattr(self, "restored"))

    def test_forecast_rejects_conflicting_modes_and_changed_checkpoint(self):
        key = self.forecast()
        with self.assertRaisesRegex(ValueError, "single result"):
            audit.restore(key, robustness=True, forecast=True)
        self.vault.assert_not_called()
        self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="later")]
        with patch.object(audit, "_forecast_proof", return_value=dict(completed_windows=107)):
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, forecast=True)
        self.assertFalse(self.restored.exists())

    def diagnostic(self, *, wrong_plan=False):
        self.forecast_key = self.forecast()
        policy = dict(forecast_sha256=self.forecast_key,
                      forecast_plan_sha256=self.key if wrong_plan else self.forecast_plan)
        self.diagnostic_plan = self.put(dict(policy=policy, creator=dict(commit="p23")))
        return self.put(dict(plan_sha256=self.diagnostic_plan, result=dict(forecast_sha256=self.forecast_key)))

    def test_diagnostic_proof_uses_only_restored_files_and_separate_html_hashes(self):
        from quantlab import explore_diagnostics, diagnostic_report
        key = self.diagnostic()
        page = b"original offline page"
        saved = digest(page)
        self.files[saved] = page
        dump = self.vault.side_effect

        def with_page(repo, command, snapshot, *args):
            if command == "dump" and args[0].endswith(".html"):
                self.assertEqual((repo, snapshot, Path(args[0]).name), ("research", "snapshot", key + ".html"))
                return page
            return dump(repo, command, snapshot, *args)
        self.vault.side_effect = with_page

        def inspect(root, identifier):
            self.assertTrue(root.is_relative_to(self.restored))
            self.assertEqual(identifier, key)
            self.assertEqual({p.stem for p in (root / "diagnostics").glob("*.json")}, {key, self.diagnostic_plan})
            self.assertEqual({p.stem for p in (root / "forecasts").glob("*.json")},
                             {self.forecast_key, self.forecast_plan})
            pairs = [dict(cost_bp=bp, concentration=dict(months=[{}]*108), ledger_sha256={},
                          growth=dict(observations=108)) for bp in (5, 15)]
            return dict(result=dict(forecast_sha256=self.forecast_key, mae=dict(observations=107), pairs=pairs))
        with patch.object(explore_diagnostics, "replay", side_effect=inspect), \
                patch.object(diagnostic_report, "render", return_value="regenerated"):
            proof = audit.restore(key, diagnostics=True, saved_report=saved)
            self.assertEqual((proof["files"], proof["original_revision"]), (11, "p23"))
            self.assertEqual(proof["saved_report_sha256"], saved)
            self.assertEqual(proof["report_sha256"], digest(b"regenerated"))
            self.assertEqual(set(proof["comparison_sha256"]), {"5", "15"})
            self.files["0"*64] = page
            with self.assertRaisesRegex(ValueError, "report checksum"):
                audit.restore(key, diagnostics=True, saved_report="0"*64)
        self.assertFalse(self.restored.exists())

    def test_diagnostic_rejects_wrong_plan_and_missing_parent(self):
        with patch.object(audit, "_diagnostic_proof") as replay:
            with self.assertRaisesRegex(ValueError, "forecast plan mismatch"):
                audit.restore(self.diagnostic(wrong_plan=True), diagnostics=True)
            key = self.diagnostic()
            self.files[self.forecast_key] += b" "
            with self.assertRaisesRegex(ValueError, "checksum"):
                audit.restore(key, diagnostics=True)
            replay.assert_not_called()

    def test_diagnostic_modes_and_checkpoint_change_fail_closed(self):
        key = self.diagnostic()
        for kwargs in (dict(diagnostics=True, forecast=True), dict(diagnostics=True, robustness=True),
                       dict(robustness=True, saved_report=key), dict(diagnostics=True, saved_report="../file")):
            with self.assertRaises(ValueError):
                audit.restore(key, **kwargs)
        self.vault.assert_not_called()
        self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="later")]
        with patch.object(audit, "_diagnostic_proof", return_value={}):
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, diagnostics=True)
        self.assertFalse(self.restored.exists())
