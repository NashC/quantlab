"""Selective encrypted trial restore, including failures before a replay can be trusted."""

import json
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

    def test_missed_rejects_relinked_influence(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(influence_sha256=parent, influence_plan_sha256=self.packet)
        receipt = self.put(dict(plan_sha256=self.put(dict(policy=policy)), result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P50 parent"):
            audit.restore(receipt,missed=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,missed=True,influence=True)

    def test_influence_rejects_relinked_feedback(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(feedback_sha256=parent, feedback_plan_sha256=self.packet)
        receipt = self.put(dict(plan_sha256=self.put(dict(policy=policy)), result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P49 parent"):
            audit.restore(receipt,influence=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,influence=True,feedback=True)

    def test_feedback_rejects_relinked_delay(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(delay_sha256=parent, delay_plan_sha256=self.packet)
        receipt = self.put(dict(plan_sha256=self.put(dict(policy=policy)), result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P48 parent"):
            audit.restore(receipt,feedback=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,feedback=True,execution_delay=True)

    def test_delay_rejects_mismatched_quote_plan(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(quote_plan_sha256=parent, quote_plan_plan_sha256=self.packet)
        receipt = self.put(dict(plan_sha256=self.put(dict(policy=policy)), result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P47 parent"):
            audit.restore(receipt,execution_delay=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,execution_delay=True,quote_pilot=True)

    def test_quote_pilot_refuses_mismatched_parent(self):
        parent = self.put(dict(plan_sha256=self.put(dict(policy={})), result=dict(policy={"unexpected":1})))
        policy = dict(quote_plan_sha256=parent)
        receipt = self.put(dict(plan_sha256=self.put(dict(policy=policy)), result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P46 inputs"):
            audit.restore(receipt, quote_pilot=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt, quote_pilot=True, quote_plan=True)

    def test_quote_plan_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(liquidity_sha256=parent, liquidity_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P45 parent"):
            audit.restore(receipt,quote_plan=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,quote_plan=True,fees=True)

    def test_liquidity_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(fees_sha256=parent, fees_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P44 parent"):
            audit.restore(receipt,liquidity=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,liquidity=True,fees=True)

    def test_fees_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(bond_check_sha256=parent, bond_check_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P43 parent"):
            audit.restore(receipt,fees=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,fees=True,bond_check=True)

    def test_bond_check_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(bands_sha256=parent, bands_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P42 parent"):
            audit.restore(receipt,bond_check=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,bond_check=True,bands=True)

    def test_bands_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(friction_sha256=parent, friction_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P41 parent"):
            audit.restore(receipt,bands=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,bands=True,friction=True)

    def test_friction_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(matched_sha256=parent, matched_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P40 parent"):
            audit.restore(receipt,friction=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,friction=True,matched=True)

    def test_matched_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(mix_sha256=parent, mix_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P39 parent"):
            audit.restore(receipt,matched=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,matched=True,mix=True)

    def test_mix_refuses_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(overlays_sha256=parent, overlays_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError,"Different P38 parent"):
            audit.restore(receipt,mix=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,mix=True,overlays=True)

    def test_overlays_refuse_relinked_parent(self):
        parent = self.put(dict(plan_sha256=self.plan))
        policy = dict(general_sha256=parent, general_plan_sha256=self.packet)
        plan = self.put(dict(policy=policy))
        receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
        with self.assertRaisesRegex(ValueError, "Different P37 parent"):
            audit.restore(receipt,overlays=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(receipt,overlays=True,general=True)

    def test_general_requires_three_distinct_matching_sources(self):
        for pins in ([self.key]*3, [self.packet,self.key]):
            policy = dict(pins=pins)
            plan = self.put(dict(policy=policy))
            receipt = self.put(dict(plan_sha256=plan,result=dict(policy=policy)))
            with self.assertRaisesRegex(ValueError, "Different P36 sources"):
                audit.restore(receipt,general=True)
        with self.assertRaisesRegex(ValueError,"single result"):
            audit.restore(self.key,general=True,chrono=True)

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

    def transfer(self, *, wrong_plan=False):
        self.forecast_key = self.forecast()
        symbols = ["QQQ", "GLD", "EFA"]
        body = dict(transfers=symbols, forecast_sha256=self.forecast_key, source_sha256=self.packet,
                    bundles={k: digest(k.encode()) for k in symbols})
        policy = dict(body, forecast_plan_sha256=self.plan if wrong_plan else self.forecast_plan)
        self.transfer_plan = self.put(dict(policy=policy, creator=dict(commit="p24")))
        return self.put(dict(plan_sha256=self.transfer_plan, result=body))

    def test_transfer_proof_follows_all_four_symbols_and_archived_page(self):
        from quantlab import explore_transfer, transfer_report

        key = self.transfer()
        page = b"archived P24 page"
        saved = digest(page)
        self.files[saved] = page
        dump = self.vault.side_effect

        def with_page(repo, command, snapshot, *args):
            if command == "dump" and args[0].endswith(".html"):
                self.assertEqual((repo, snapshot), ("research", "snapshot"))
                self.assertEqual(Path(args[0]), audit.b.LAB / "history/exploration-p17/transfers" / (key + ".html"))
                return page
            return dump(repo, command, snapshot, *args)
        self.vault.side_effect = with_page

        def inspect(root, identifier):
            self.assertTrue(root.is_relative_to(self.restored))
            self.assertEqual(key, identifier)
            self.assertEqual({p.stem for p in (root / "transfers").glob("*.json")}, {key, self.transfer_plan})
            self.assertFalse((root / "diagnostics").exists())
            self.assertEqual(len(list((root / "forecasts").glob("*.json"))), 2)
            body = json.loads(self.files[key])["result"]
            accounts = [dict(key=k, slippage_bp=s, ledger_sha256=key)
                        for k in ("baseline", "ewma", "passive") for s in ("0", "10")]
            sample = dict(predictions=[{}]*108, accuracy=dict(windows=[{}]*107), accounts=accounts)
            return dict(result=dict(body, passed=["QQQ"], results=dict.fromkeys(["SPY", *body["transfers"]], sample)))

        with patch.object(explore_transfer, "replay", side_effect=inspect), \
                patch.object(transfer_report, "render", return_value="reviewed P24"):
            proof = audit.restore(key, transfer=True, saved_report=saved)
            self.assertEqual((proof["files"], proof["original_revision"]), (11, "p24"))
            self.assertEqual(proof["saved_report_sha256"], saved)
            self.assertEqual(proof["report_sha256"], digest(b"reviewed P24"))
            self.assertEqual(sum(map(len, proof["ledger_sha256"].values())), 24)
        self.assertFalse(self.restored.exists())

    def test_transfer_rejects_relinked_parent_or_corrupt_receipt(self):
        with patch.object(audit, "_transfer_proof") as replay:
            with self.assertRaisesRegex(ValueError, "restored forecast"):
                audit.restore(self.transfer(wrong_plan=True), transfer=True)
            key = self.transfer()
            body = json.loads(self.files[key])
            body["result"]["transfers"].remove("GLD")
            with self.assertRaisesRegex(ValueError, "inputs differ"):
                audit.restore(self.put(body), transfer=True)
            self.files[self.transfer_plan] += b" "
            with self.assertRaisesRegex(ValueError, "checksum"):
                audit.restore(key, transfer=True)
            replay.assert_not_called()

    def test_transfer_rejects_mixed_modes_and_checkpoint_changes(self):
        key = self.transfer()
        with self.assertRaisesRegex(ValueError, "single result"):
            audit.restore(key, diagnostics=True, transfer=True)
        self.vault.assert_not_called()
        self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="changed")]
        with patch.object(audit, "_transfer_proof", return_value={}):
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, transfer=True)
        self.assertFalse(self.restored.exists())

    def allocation(self, *, wrong_plan=False):
        transfer = self.transfer()
        body = dict(transfer_sha256=transfer, source_sha256=self.packet, fixed_percent=list(range(0, 81, 10)))
        policy = dict(body, transfer_plan_sha256=self.plan if wrong_plan else self.transfer_plan,
                      forecast_sha256=self.forecast_key)
        self.allocation_plan = self.put(dict(policy=policy, creator=dict(commit="p25")))
        return self.put(dict(plan_sha256=self.allocation_plan, result=body))

    def test_allocation_recovery_follows_p24_and_checks_all_costs(self):
        from quantlab import explore_allocations, allocation_report

        key = self.allocation()
        page = b"saved allocations"
        saved = digest(page)
        self.files[saved] = page
        dump = self.vault.side_effect

        def with_page(repo, command, snapshot, *args):
            if command == "dump" and args[0].endswith(".html"):
                self.assertEqual((repo, snapshot), ("research", "snapshot"))
                self.assertEqual(Path(args[0]), audit.b.LAB / "history/exploration-p17/allocations" / (key + ".html"))
                return page
            return dump(repo, command, snapshot, *args)

        self.vault.side_effect = with_page
        accounts = {name: dict(ledger_sha256=key) for name in
                    ["ewma", "baseline", "passive", *(f"fixed_{i}" for i in range(0, 81, 10))]}

        def inspect(root, identifier):
            self.assertTrue(root.is_relative_to(self.restored))
            self.assertEqual(key, identifier)
            self.assertEqual({p.stem for p in (root / "allocations").glob("*.json")}, {key, self.allocation_plan})
            self.assertEqual(len(list((root / "transfers").glob("*.json"))), 2)
            self.assertFalse((root / "diagnostics").exists())
            cases = [dict(accounts=accounts, cost_bp=bp, analysis=dict(windows=[{}]*73)) for bp in (5, 15)]
            body = json.loads(self.files[key])["result"]
            return dict(result=dict(body, results=dict.fromkeys(["QQQ", "GLD", "SPY", "EFA"], cases)))

        with patch.object(explore_allocations, "replay", side_effect=inspect), \
                patch.object(allocation_report, "render", return_value="reviewed"):
            proof = audit.restore(key, allocations=True, saved_report=saved)
            self.assertEqual((proof["files"], proof["original_revision"]), (13, "p25"))
            self.assertEqual(proof["report_sha256"], digest(b"reviewed"))
            self.assertEqual(proof["saved_report_sha256"], saved)
            self.assertEqual(sum(len(row) for row in proof["ledger_sha256"].values()), 96)
            accounts.pop("fixed_0")
            with self.assertRaisesRegex(ValueError, "Incomplete allocation"):
                audit.restore(key, allocations=True)
        self.assertFalse(self.restored.exists())

    def test_allocation_wrong_plan_corrupt_parent_and_missing_pin(self):
        with patch.object(audit, "_allocation_proof") as replay:
            with self.assertRaisesRegex(ValueError, "differ from restored P24"):
                audit.restore(self.allocation(wrong_plan=True), allocations=True)
            key = self.allocation()
            with self.assertRaisesRegex(ValueError, "single result"):
                audit.restore(key, allocations=True, transfer=True)
            self.files[self.transfer_plan] += b" "
            with self.assertRaisesRegex(ValueError, "checksum"):
                audit.restore(key, allocations=True)
            key = self.allocation()
            self.checkpoint["authority"].clear()
            with self.assertRaisesRegex(ValueError, "protected source"):
                audit.restore(key, allocations=True)
            replay.assert_not_called()

    def test_allocation_changed_checkpoint_prevents_proof(self):
        key = self.allocation()
        self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="later")]
        with patch.object(audit, "_allocation_proof", return_value={}):
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, allocations=True)
        self.assertFalse(self.restored.exists())

    def annual(self, *, wrong_plan=False):
        allocation = self.allocation()
        body = dict(allocation_sha256=allocation, source_sha256=self.packet)
        policy = dict(body, allocation_plan_sha256=self.plan if wrong_plan else self.allocation_plan,
                      transfer_sha256=json.loads(self.files[allocation])["result"]["transfer_sha256"])
        self.annual_plan = self.put(dict(policy=policy, creator=dict(commit="p26")))
        return self.put(dict(plan_sha256=self.annual_plan, result=body))

    def test_annual_restore_checks_all_decisions_and_accounts(self):
        from quantlab import annual_report, explore_annual

        key = self.annual()
        accounts = {name: dict(ledger_sha256=key) for name in ("annual", "initial", "ewma", "passive")}
        decisions = [dict(year=y) for y in range(2020, 2026)]

        def inspect(root, identifier):
            self.assertTrue(root.is_relative_to(self.restored))
            self.assertEqual(identifier, key)
            for folder in ("annual", "allocations", "transfers"):
                self.assertEqual(len(list((root / folder).glob("*.json"))), 2)
            body = json.loads(self.files[key])["result"]
            cases = [dict(cost_bp=bp, accounts=accounts, years=decisions) for bp in (5, 15)]
            study = dict(choices=decisions, cases=cases)
            return dict(result=dict(body, results=dict.fromkeys(["SPY", "QQQ", "GLD", "EFA"], study)))

        with patch.object(explore_annual, "replay", side_effect=inspect), \
                patch.object(annual_report, "render", return_value="annual"):
            proof = audit.restore(key, annual=True)
            self.assertEqual((proof["files"], proof["original_revision"]), (15, "p26"))
            self.assertEqual(proof["report_sha256"], digest(b"annual"))
            self.assertEqual(len(proof["choices_sha256"]), 4)
            self.assertEqual(sum(len(r) for r in proof["ledger_sha256"].values()), 32)
            accounts.pop("initial")
            with self.assertRaisesRegex(ValueError, "Incomplete annual"):
                audit.restore(key, annual=True)
            decisions.pop()
            with self.assertRaisesRegex(ValueError, "Missing annual"):
                audit.restore(key, annual=True)
        self.assertFalse(self.restored.exists())

    def test_annual_restore_rejects_wrong_ancestry_and_changed_snapshot(self):
        with patch.object(audit, "_annual_proof", return_value={}) as replay:
            with self.assertRaisesRegex(ValueError, "differ from restored P25"):
                audit.restore(self.annual(wrong_plan=True), annual=True)
            key = self.annual()
            with self.assertRaisesRegex(ValueError, "single result"):
                audit.restore(key, annual=True, allocations=True)
            self.files[self.allocation_plan] += b" "
            with self.assertRaisesRegex(ValueError, "checksum"):
                audit.restore(key, annual=True)
            replay.assert_not_called()
            key = self.annual()
            self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="later")]
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, annual=True)
        self.assertFalse(self.restored.exists())

    def multi(self):
        data = {"manifest.json": self.put({"id": "manifest"}), "dataset.json": self.put({"id": "data"}),
                "quality.json.gz": self.put({"id": "quality"})}
        inputs = dict(bundle_sha256=data["manifest.json"], dataset_sha256=data["dataset.json"],
                      quality_sha256=data["quality.json.gz"])
        screen = dict(state="READY", inputs=inputs)
        plan = self.put(dict(creator=dict(commit="p27"), policy=dict(screen=screen)))
        accounts = {k: dict(ledger_sha256=self.packet) for k in ["equal", "inverse", "parity", "benchmark", "passive"]}
        body = dict(screen=screen, cases=[dict(cost_bp=bp, accounts=accounts) for bp in (5, 15)], decisions=[{}]*72)
        packet = dict(plan_sha256=plan, result=body)
        key = self.put(packet)
        original = self.vault.side_effect

        def restore(repo, command, snapshot, *args):
            if command == "dump":
                return original(repo, command, snapshot, *args)
            self.assertEqual((repo, command, snapshot), ("research", "restore", "snapshot"))
            self.restored = Path(args[args.index("--target")+1])
            target = self.restored / Path(args[-1]).relative_to("/")
            target.mkdir(mode=0o700, parents=True)
            for name, h in data.items():
                (target / name).write_bytes(self.files[h])

        self.vault.side_effect = restore
        return key, packet

    def test_multi_restores_its_own_pin_and_checks_every_account(self):
        from quantlab import explore_multi, multi_report

        key, packet = self.multi()

        def inspect(root, identifier):
            self.assertEqual(identifier, key)
            self.assertTrue(root.is_relative_to(self.restored))
            self.assertEqual(len(list((root / "multi").glob("*.json"))), 2)
            self.assertEqual(len(list((root / "pins").glob("*/manifest.json"))), 1)
            return packet

        with patch.object(explore_multi, "replay", side_effect=inspect), \
                patch.object(multi_report, "render", return_value="report"):
            proof = audit.restore(key, multi=True)
            self.assertEqual(proof["files"], 5)
            self.assertEqual(len(proof["ledger_sha256"]["5"]), 5)
            self.assertEqual(proof["report_sha256"], digest(b"report"))
            self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="later")]
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, multi=True)
        self.assertFalse(self.restored.exists())

    def test_multi_missing_or_changed_pin_stops_before_replay(self):
        from quantlab import explore_multi

        key, packet = self.multi()
        with patch.object(explore_multi, "replay") as replay:
            with self.assertRaisesRegex(ValueError, "single result"):
                audit.restore(key, multi=True, annual=True)
            self.files[packet["result"]["screen"]["inputs"]["quality_sha256"]] += b"x"
            with self.assertRaisesRegex(ValueError, "bundle changed"):
                audit.restore(key, multi=True)
            replay.assert_not_called()
        self.assertFalse(self.restored.exists())

    def equity(self, wrong=False):
        from quantlab import equity_mix

        self.parent, original = self.multi()
        screen = original["result"]["screen"]
        policy = dict(multi_sha256=self.parent, multi_plan_sha256=self.key if wrong else original["plan_sha256"],
                      bundle_sha256=screen["inputs"]["bundle_sha256"], targets=equity_mix.targets())
        plan = self.put(dict(creator=dict(commit="p28"), policy=policy))
        accounts = {k: dict(ledger_sha256=self.packet) for k in policy["targets"]}
        body = dict(screen=screen, multi_sha256=self.parent, targets=policy["targets"],
                    cases=[dict(cost_bp=bp, accounts=accounts) for bp in (5, 15)])
        packet = dict(plan_sha256=plan, result=body)
        return self.put(packet), packet

    def test_equity_restores_both_pairs_and_pin(self):
        from quantlab import explore_equity, equity_report

        key, packet = self.equity()

        def inspect(root, identifier):
            self.assertEqual(key, identifier)
            self.assertTrue(root.is_relative_to(self.restored))
            for name in ("equity", "multi"):
                self.assertEqual(len(list((root / name).glob("*.json"))), 2)
            return packet

        with patch.object(explore_equity, "replay", side_effect=inspect), patch.object(
                equity_report, "render", return_value="equity"):
            proof = audit.restore(key, equity=True)
            self.assertEqual(proof["files"], 7)
            self.assertEqual(proof["multi_sha256"], self.parent)
            self.assertEqual(sum(map(len, proof["ledger_sha256"].values())), 24)
            self.assertEqual(proof["report_sha256"], digest(b"equity"))
            self.check.side_effect = [self.checkpoint, dict(self.checkpoint, snapshot="later")]
            with self.assertRaisesRegex(ValueError, "snapshot changed"):
                audit.restore(key, equity=True)
        self.assertFalse(self.restored.exists())

    def test_resilience_requires_every_scenario_and_parent(self):
        from quantlab import explore_resilience, resilience_report, resilience_study as study

        _, original = self.multi()
        screen = original["result"]["screen"]
        screens = dict(signal_screen=screen, score_screen=screen)
        previous = self.put(dict(policy=screens))
        parent = self.put(dict(plan_sha256=previous, result=screens))
        policy = dict(dynamic_sha256=parent, dynamic_plan_sha256=previous, screens=screens)
        plan = self.put(dict(creator=dict(commit="p31"), policy=policy))
        item = dict(ledger_sha256=self.packet)
        accounts = {k: dict(cases=dict.fromkeys([*study.SCENARIOS, "matched"], item)) for k in study.design()}
        body = dict(dynamic_sha256=parent, screens=screens, accounts=accounts, statistics=study.design(),
                    controls=dict.fromkeys(study.design().values(), item))
        packet = dict(plan_sha256=plan, result=body)
        with patch.object(explore_resilience, "replay", return_value=packet), patch.object(
                resilience_report, "render", return_value="report"):
            proof = audit.restore(self.put(packet), resilience=True)
            self.assertEqual(proof["files"], 7)
            self.assertEqual(sum(map(len, proof["ledger_sha256"].values())), 56)
            del accounts["trend_126"]["cases"]["delay"]
            with self.assertRaisesRegex(ValueError, "Incomplete P31"):
                audit.restore(self.put(packet), resilience=True)
            body["dynamic_sha256"] = self.key
            with self.assertRaisesRegex(ValueError, "restored P30"):
                audit.restore(self.put(packet), resilience=True)

    def test_downside_requires_all_paths_and_parent_links(self):
        from quantlab import explore_downside, downside_report, downside_study, resilience_study
        _, original = self.multi()
        screen = original["result"]["screen"]
        screens = dict(signal_screen=screen, score_screen=screen)
        first = self.put(dict(policy=screens))
        dynamic = self.put(dict(plan_sha256=first, result=screens))
        links = dict(dynamic_sha256=dynamic, screens=screens)
        prior = self.put(dict(policy=dict(links, dynamic_plan_sha256=first)))
        parent = self.put(dict(plan_sha256=prior, result=links))
        policy = dict(links, resilience_plan_sha256=prior, resilience_sha256=parent)
        plan = self.put(dict(creator=dict(commit="p32"), policy=policy))
        rules = resilience_study.design()
        names = [*rules, *downside_study.CONTROLS, *("matched_"+k for k in rules)]
        accounts = dict.fromkeys(names, dict(summary=dict(ledger_sha256=self.packet)))
        body = dict(resilience_sha256=parent, screens=screens, accounts=accounts,
                    samples=dict.fromkeys(names), attribution=rules)
        packet = dict(plan_sha256=plan, result=body)
        with patch.object(explore_downside, "replay", return_value=packet), patch.object(
                downside_report, "render", return_value="report"):
            proof = audit.restore(self.put(packet), downside=True)
            self.assertEqual((proof["files"], len(proof["ledger_sha256"])), (9, 21))
            from quantlab import explore_tails, tail_report
            links33 = dict(downside_sha256=self.put(packet), downside_plan_sha256=plan)
            plan33 = self.put(dict(creator=dict(commit="p33"), policy=links33))
            pairs = {k: dict.fromkeys([v,"matched_"+k]) for k,v in rules.items()}
            cases = dict.fromkeys(["63","126","252"], dict(accounts=accounts,pairs=pairs))
            receipt = dict(plan_sha256=plan33, result=dict(policy=links33, scenarios=cases))
            with patch.object(explore_tails,"replay",return_value=receipt), patch.object(
                    tail_report,"render",return_value="report"):
                self.assertEqual(audit.restore(self.put(receipt), tails=True)["files"], 11)
                del cases["63"]
                with self.assertRaisesRegex(ValueError, "Incomplete P33"):
                    audit.restore(self.put(receipt), tails=True)
            from quantlab import explore_blend, blend_report, blend_execution
            rows = {k:dict.fromkeys(blend_execution.CASES, dict(ledger_sha256=self.packet)) for k in blend_execution.ACCOUNTS}
            blend = dict(plan_sha256=plan33, result=dict(policy=links33, accounts=rows,
                         orders_sha256=dict.fromkeys(rows), sensitivity={}))
            with patch.object(explore_blend,"replay",return_value=blend), patch.object(
                    blend_report,"render",return_value="report"):
                proof = audit.restore(self.put(blend), blend=True)
                self.assertEqual(sum(map(len,proof["ledger_sha256"].values())), 24)
                from quantlab import explore_chrono, chrono_report
                links35 = dict(blend_sha256=self.put(blend), blend_plan_sha256=plan33)
                plan35 = self.put(dict(creator=dict(commit="p35"), policy=links35))
                case = dict(accounts=dict.fromkeys(chrono_report.LABELS,dict(ledger_sha256=self.packet)),
                            choices=[dict(year=y) for y in range(2011,2026)])
                chrono = dict(plan_sha256=plan35,result=dict(policy=links35,
                              cases=dict.fromkeys(blend_execution.CASES,case)))
                with patch.object(explore_chrono,"replay",return_value=chrono), patch.object(
                        chrono_report,"render",return_value="report"):
                    self.assertEqual(audit.restore(self.put(chrono),chrono=True)["files"],13)
                    case["choices"].pop()
                    with self.assertRaisesRegex(ValueError,"Incomplete P35"):
                        audit.restore(self.put(chrono),chrono=True)
                del rows["blend"]["delay"]
                with self.assertRaisesRegex(ValueError, "Incomplete P34"):
                    audit.restore(self.put(blend), blend=True)
            del body["samples"]["spy_80"]
            with self.assertRaisesRegex(ValueError, "Incomplete P32"):
                audit.restore(self.put(packet), downside=True)
            body["resilience_sha256"] = self.key
            with self.assertRaisesRegex(ValueError, "P32 source"):
                audit.restore(self.put(packet), downside=True)

    def test_dynamic_restores_full_pin_and_both_pairs(self):
        from quantlab import dynamic_report, dynamic_walk, explore_dynamic

        _, original = self.multi()
        screen = original["result"]["screen"]
        old_plan = self.put(dict(policy=dict(screen=screen)))
        parent = self.put(dict(plan_sha256=old_plan, result=dict(screen=screen)))
        policy = dict(history_sha256=parent, history_plan_sha256=old_plan, score_screen=screen, signal_screen=screen)
        plan = self.put(dict(creator=dict(commit="p30"), policy=policy))
        accounts = {k: dict(ledger_sha256=self.packet) for k in dynamic_walk.NAMES}
        body = dict(history_sha256=parent, score_screen=screen, decisions=list(range(216)),
                    cases=[dict(cost_bp=bp, accounts=accounts) for bp in (5, 15)])
        packet = dict(plan_sha256=plan, result=body)
        key = self.put(packet)

        def inspect(root, identifier):
            self.assertEqual(identifier, key)
            self.assertTrue(root.is_relative_to(self.restored))
            for directory in ("dynamic", "history"):
                self.assertEqual(len(list((root / directory).glob("*.json"))), 2)
            return packet

        with patch.object(explore_dynamic, "replay", side_effect=inspect), patch.object(
                dynamic_report, "render", return_value="dynamic"):
            proof = audit.restore(key, dynamic=True)
            self.assertEqual(proof["files"], 7)
            self.assertEqual(proof["history_sha256"], parent)
            self.assertEqual(proof["report_sha256"], digest(b"dynamic"))
            self.assertEqual(sum(map(len, proof["ledger_sha256"].values())), 22)
            with self.assertRaisesRegex(ValueError, "single result"):
                audit.restore(key, dynamic=True, history=True)
            changed = self.put(dict(packet, result=dict(body, history_sha256=self.key)))
            with self.assertRaisesRegex(ValueError, "restored P29"):
                audit.restore(changed, dynamic=True)

    def test_history_restores_all_three_receipt_pairs(self):
        from quantlab import explore_history, history_report

        parent, source = self.equity()
        screen = dict(source["result"]["screen"], common=4529)
        policy = dict(equity_sha256=parent, equity_plan_sha256=source["plan_sha256"],
                      screen=screen, targets=source["result"]["targets"])
        plan = self.put(dict(creator=dict(commit="p29"), policy=policy))
        body = dict(equity_sha256=parent, screen=screen, targets=policy["targets"], cases=source["result"]["cases"])
        packet = dict(plan_sha256=plan, result=body)
        key = self.put(packet)

        def inspect(root, identifier):
            self.assertEqual(identifier, key)
            self.assertTrue(root.is_relative_to(self.restored))
            for directory in ("multi", "equity", "history"):
                self.assertEqual(len(list((root / directory).glob("*.json"))), 2)
            return packet

        with patch.object(explore_history, "replay", side_effect=inspect), patch.object(
                history_report, "render", return_value="history"):
            proof = audit.restore(key, history=True)
            self.assertEqual(proof["files"], 9)
            self.assertEqual(proof["equity_sha256"], parent)
            self.assertEqual(proof["report_sha256"], digest(b"history"))
            self.assertEqual(sum(map(len, proof["ledger_sha256"].values())), 24)
            with self.assertRaisesRegex(ValueError, "single result"):
                audit.restore(key, history=True, equity=True)
            changed = self.put(dict(packet, result=dict(body, equity_sha256=self.key)))
            with self.assertRaisesRegex(ValueError, "restored P28"):
                audit.restore(changed, history=True)

    def test_equity_rejects_unrelated_plan_before_restore(self):
        key, _ = self.equity(wrong=True)
        with self.assertRaisesRegex(ValueError, "single result"):
            audit.restore(key, equity=True, multi=True)
        with self.assertRaisesRegex(ValueError, "restored P27"):
            audit.restore(key, equity=True)
        self.assertFalse(hasattr(self, "restored"))
