"""Readiness uses only the synthetic v2 projection, QA snapshot and local pins."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import duckdb

import test_explore as fixtures
from test_explore_variants import request
from quantlab import explore_inputs, explore_readiness as readiness, research_engine, world_quality
from quantlab.codec import digest, json_bytes


def study(*codes):
    plan = request()
    plan["portfolio"]["weights"] = {c: str(100 // len(codes)) for c in codes}
    plan["benchmark"]["weights"] = {codes[0]: "100"}
    return plan


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.root = self.fx.root / "readiness"
        self.source = dict(database=self.fx.database, quality=self.fx.quality)
        self.enterContext(patch.object(research_engine, "simulate", side_effect=AssertionError("Unexpected scoring")))

    def assess(self, plans):
        return readiness.assess(self.root, plans, **self.source)

    def test_same_pin_different_windows_and_offline_replay(self):
        plans = dict(clean=study("QQQ", "ZERO"), longer=study("ZERO", "QQQ") | dict(start="2025-03-28"),
                     gap=study("QQQ", "GAP"))
        with patch.object(explore_inputs, "pin", wraps=explore_inputs.pin) as pin:
            report = self.assess(plans)
        self.assertEqual(pin.call_count, 2)
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["quality_sha256"], digest(self.fx.quality.read_bytes()))
        for call in pin.call_args_list:
            self.assertEqual(call.kwargs["expected_checkpoint"], report["checkpoint"])
        rows = report["studies"]
        clean, longer, gap = rows["clean"], rows["longer"], rows["gap"]
        self.assertEqual(clean["state"], "READY")
        self.assertEqual(clean["expected_sessions"], clean["common_sessions"])
        self.assertEqual(clean["instruments"]["US:ZERO"]["counts"]["excluded_all_zero_price_rows"], 1)
        self.assertEqual(clean["instruments"]["US:QQQ"]["adjustments"]["intervals"], 2)
        self.assertTrue(clean["warnings"])
        self.assertEqual(longer["bundle_sha256"], clean["bundle_sha256"])
        self.assertNotEqual(longer["window_sha256"], clean["window_sha256"])
        self.assertEqual((longer["state"], longer["expected_sessions"], longer["common_sessions"]),
                         ("BLOCKED", 4, 3))
        self.assertEqual(gap["common_sessions"], 2)
        self.assertEqual(gap["instruments"]["US:GAP"]["missing_sessions"], ["2025-04-01"])
        self.assertEqual(gap["blockers"], ["US:GAP: 1 missing sessions starting 2025-04-01"])
        self.fx.database.unlink()
        self.fx.quality.unlink()
        for key, row in rows.items():
            self.assertNotIn("result", row)
            self.assertEqual(readiness.replay(self.root, plans[key], row, expected_checkpoint=report["checkpoint"]), row)

    def test_multiple_missing_or_blocked_histories_do_not_hide_peers(self):
        plans = dict(mixed=study("PART", "MISSING", "BAD", "QQQ"), absent=study("MISSING"), good=study("QQQ"))
        report = self.assess(plans)
        mixed, absent, good = (report["studies"][name] for name in plans)
        for row in mixed, absent:
            self.assertEqual(row["state"], "BLOCKED")
            self.assertIsNone(row["bundle_sha256"])
            self.assertIsNone(row["window_sha256"])
            self.assertEqual(row["common_sessions"], 0)
        instruments = mixed["instruments"]
        self.assertEqual(instruments["US:PART"]["missing_endpoints"], ["splits"])
        self.assertEqual(instruments["US:PART"]["empty_endpoints"], ["div"])
        self.assertEqual(instruments["US:MISSING"]["missing_endpoints"], ["eod", "div", "splits"])
        self.assertIn("Blocked history", instruments["US:BAD"]["blockers"][0])
        self.assertTrue(any("invalid close or volume" in b for b in instruments["US:BAD"]["blockers"]))
        self.assertEqual(instruments["US:QQQ"], good["instruments"]["US:QQQ"])
        self.assertEqual(good["state"], "READY")
        with self.assertRaisesRegex(ValueError, "complete local pin"):
            readiness.replay(self.root, plans["mixed"], mixed, expected_checkpoint=report["checkpoint"])

    def test_window_identity_ignores_unrelated_changes_and_binds_actions(self):
        plan = study("QQQ")
        first = self.assess(dict(q=plan))["studies"]["q"]
        changed = fixtures.ExplorationTests()
        self.addCleanup(changed.doCleanups)
        changed.setUp(closes={"BIL": [10, 12, 11]})
        second = readiness.assess(self.root, dict(q=plan), database=changed.database,
                                  quality=changed.quality)["studies"]["q"]
        self.assertNotEqual(first["bundle_sha256"], second["bundle_sha256"])
        self.assertEqual(first["window_sha256"], second["window_sha256"])
        data = explore_inputs.load(self.root / "pins" / first["bundle_sha256"])
        history = data["histories"][0]
        sessions = [r["session"] for r in history["prices"]]
        history["prices"][0].update(receipt=8, sha256="0"*64, ordinal=11)
        history["distributions"].append(dict(ex_date=sessions[0], original_amount="1"))
        self.assertEqual(readiness._window_hash([history], sessions), first["window_sha256"])
        history["distributions"][0]["ex_date"] = sessions[1]
        self.assertNotEqual(readiness._window_hash([history], sessions), first["window_sha256"])

    def test_replay_rejects_other_request_checkpoint_or_modified_pin(self):
        plan = request()
        report = self.assess(dict(example=plan))
        row, checkpoint = report["studies"]["example"], report["checkpoint"]
        self.assertEqual(row["request_sha256"], digest(json_bytes(plan)))
        altered = deepcopy(row)
        altered["instruments"]["US:BIL"]["warnings"] = []
        for settings, saved, expected in ((plan | dict(fee_bp="1"), row, checkpoint),
                                          (plan, altered, checkpoint), (plan, row, checkpoint | dict(responses=0)),
                                          (plan, row | dict(bundle_sha256="../pins"), checkpoint)):
            with self.assertRaises(ValueError):
                readiness.replay(self.root, settings, saved, expected_checkpoint=expected)
        path = self.root / "pins" / row["bundle_sha256"] / "dataset.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "dataset changed"):
            readiness.replay(self.root, plan, row, expected_checkpoint=checkpoint)

    def test_quality_refresh_during_batch_cannot_mix_checkpoints_or_lag(self):
        original = digest(self.fx.quality.read_bytes())
        snapshot = world_quality.read_snapshot(self.fx.quality)
        snapshot["report"].update(database_state="partial", projection_lag_receipts=17)
        pin = explore_inputs.pin

        def refresh(*args, **kwargs):
            world_quality.write_snapshot(self.fx.quality, **snapshot, replace=True)
            return pin(*args, **kwargs)

        plans = dict(first=study("QQQ"), next=study("BIL"))
        with patch.object(explore_inputs, "pin", side_effect=refresh):
            report = self.assess(plans)
        self.assertEqual(report["database_state"], "caught_up")
        self.assertEqual({r["quality_sha256"] for r in report["studies"].values()}, {original})
        later = self.assess(plans)
        self.assertEqual(later["projection_lag_receipts"], 17)
        self.assertNotEqual(later["quality_sha256"], original)
        for row in later["studies"].values():
            self.assertIn("17 receipts", row["limitations"][-1])

    def test_projection_and_quality_errors_are_fatal_even_for_incomplete_studies(self):
        plans = dict(incomplete=study("PART"))
        snapshot = world_quality.read_snapshot(self.fx.quality)
        report = deepcopy(snapshot["report"])
        report["checkpoint"]["responses"] += 1
        world_quality.write_snapshot(self.fx.quality, report, snapshot["index"], replace=True)
        with self.assertRaisesRegex(ValueError, "matching replay-verified"):
            self.assess(plans)
        world_quality.write_snapshot(self.fx.quality, **snapshot, replace=True)
        with duckdb.connect(str(self.fx.database)) as db:
            db.execute("UPDATE prices SET volume=volume+1")
        with self.assertRaisesRegex(ValueError, "Projection table checks failed"):
            self.assess(plans)

    def test_invalid_plan_is_rejected_before_pinning_anything(self):
        invalid = request()
        invalid["portfolio"]["weights"]["OTHER"] = "0"
        for plans in ({}, dict(ok=request(), invalid=invalid), dict(bad=request() | dict(start="2025-03-30"))):
            with self.assertRaises(ValueError):
                self.assess(plans)
        self.assertFalse(self.root.exists())

    def test_temporary_joint_export_matches_individual_scopes_even_with_missing_peers(self):
        plans = dict(good=study("QQQ", "BIL"), gap=study("QQQ", "GAP"), excluded=study("ZERO"))
        with patch.object(explore_inputs, "pin", wraps=explore_inputs.pin) as pin:
            shared = readiness.assess(self.root, plans, shared=True, **self.source)
            self.assertEqual(pin.call_count, 1)
        plans.update(missing=study("MISSING", "QQQ"), partial=study("PART"))
        ordinary = self.assess(plans)
        partial = readiness.assess(self.root, plans, shared=True, **self.source)
        for report in shared, partial:
            for key, row in report["studies"].items():
                other = ordinary["studies"][key]
                self.assertEqual(bool(row["bundle_sha256"]), bool(other["bundle_sha256"]))
                self.assertEqual(row | dict(bundle_sha256=None), other | dict(bundle_sha256=None))
