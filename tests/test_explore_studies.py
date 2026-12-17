"""Integration checks for a fixed batch, ephemeral monitoring and archive-independent replay."""

from copy import deepcopy
from datetime import timedelta
import fcntl
from pathlib import Path
import unittest
from unittest.mock import patch

import test_explore as fixtures
from test_explore_readiness import study
from quantlab import explore_studies as batch, explore_variants, research_engine
from quantlab import explore_inputs, world_monitor
from quantlab.codec import digest, json_bytes
from quantlab.records import read_json


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp(closes={"QQQ": [10, 12, 9], "BIL": [10, 10, 11]})
        self.library = self.fx.root / "private"
        self.folder = self.library / "studies"
        self.requests = {k: study("QQQ", ticker) for k, ticker in (
            ("gold", "BIL"), ("nasdaq", "ZERO"), ("international", "PART"))}
        self.requests.update({k + "-2025": study("QQQ", "GAP") for k in list(self.requests)})
        for plan in self.requests.values():
            plan["portfolio"]["frequency"] = "buy_and_hold"
        self.enterContext(patch.object(batch, "plans", return_value=self.requests))
        for module in (batch, explore_variants):
            self.enterContext(patch.object(module, "_provenance", return_value={"commit": "test"}))

    def invoke(self, step, *args, exit_code=0):
        inputs = self.fx.inputs if step != "replay" else []
        return self.fx.invoke("studies", step, "--out", self.library, *inputs, *args, exit_code=exit_code)

    def test_automatic_refresh_cannot_score_and_fails_closed(self):
        with patch.object(research_engine, "simulate", side_effect=AssertionError("No scores")):
            result = self.invoke("check")
            self.assertEqual(result["studies"]["gold"], "READY")
            self.assertEqual(result["studies"]["international"], "BLOCKED")
            self.assertEqual(result["studies"]["gold-2025"], "BLOCKED")
            self.assertFalse((self.library / "pins").exists())
            page = Path(result["readiness"])
            self.assertIn("First check", page.read_text())
            self.invoke("check")
            self.assertIn("No change", page.read_text())
            self.fx.quality.unlink()
            self.invoke("check", exit_code=1)
            self.assertIn("Readiness unavailable", page.read_text())
            self.assertNotIn("READY", page.read_text())
            self.assertFalse((self.library / "runs").exists())

    def test_monitor_restarts_on_writer_lock_only_and_bounds_retries(self):
        original = batch._refresh
        busy = batch.duckdb.IOException("Conflicting lock is held in writer")
        scratch = []

        def once(root, *args, **kwargs):
            scratch.append(root)
            if len(scratch) == 1:
                raise busy
            self.assertFalse(scratch[0].exists())
            return original(root, *args, **kwargs)

        def backup_during_wait(seconds):
            with (self.folder / ".lock").open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)

        with patch.object(batch.time, "sleep", side_effect=backup_during_wait) as pause, \
                patch.object(batch, "_refresh", side_effect=once):
            self.assertEqual(self.invoke("check", "--wait-for-writer")["studies"]["gold"], "READY")
            pause.assert_called_once_with(60)
            self.assertNotEqual(*scratch)
        for error, options, sleeps in ((busy, [], 0), (busy, ["--wait-for-writer"], 5),
                                       (batch.duckdb.IOException("bad data"), ["--wait-for-writer"], 0)):
            with patch.object(batch.time, "sleep") as pause, patch.object(batch, "_refresh", side_effect=error):
                self.invoke("check", *options, exit_code=1)
                self.assertEqual(pause.call_count, sleeps)
                self.assertIn("Readiness unavailable", (self.folder / "readiness.html").read_text())

    def test_save_and_restore_with_incomplete_peer_and_corruption(self):
        self.requests["gold-2025"] = self.requests["gold"]
        result = self.invoke("run")
        self.assertEqual(result["comparisons"], 2)
        self.assertFalse(result["research_authorized"])
        key = result["sha256"]
        packet = batch._get(self.folder, key)
        self.assertEqual(set(packet["results"]), {"gold", "nasdaq"})
        self.assertIn("Matched portfolio comparisons", Path(result["results"]).read_text())
        self.invoke("check")
        self.fx.database.unlink()
        self.fx.quality.unlink()
        self.assertEqual(self.invoke("replay", "--sha256", key)["state"], "REPLAY_VERIFIED")
        self.invoke("replay", "--sha256", "../x", exit_code=1)
        receipt = self.library / "runs" / (packet["results"]["gold"]["id"] + ".json")
        receipt.write_bytes(receipt.read_bytes() + b" ")
        self.invoke("replay", "--sha256", key, exit_code=1)
        with self.assertRaisesRegex(ValueError, "checksum"):
            path = self.folder / (key + ".json")
            path.write_bytes(path.read_bytes() + b" ")
            batch.replay(self.library, self.folder, key)

    def test_affected_comparison_stays_flagged_across_checks(self):
        self.invoke("run")
        self.requests["gold"] = study("QQQ", "GAP")
        for _ in range(2):
            self.invoke("check")
            report = read_json(self.folder / "last-check.json")["body"]
            self.assertIn("Recheck saved run", report["changes"]["gold"])
            self.assertNotIn("Recheck", report["changes"]["nasdaq"])
            self.assertEqual(report["results"], {})

    def test_no_eligible_full_period_returns_no_scores(self):
        for key in ("gold", "nasdaq", "international"):
            self.requests[key] = study("QQQ", "GAP")
        self.requests["gold-2025"] = study("QQQ", "BIL")
        with patch.object(research_engine, "simulate", side_effect=AssertionError("No scores")):
            self.invoke("run", exit_code=2)
        self.assertFalse((self.folder / "latest-run.json").exists())

    def test_matching_checks_daily_path_even_with_equal_summaries(self):
        with self.assertRaisesRegex(ValueError, "benchmark"):
            batch._matched({key: {"summary": {"benchmark": {}}, "benchmark_path_sha256": key}
                            for key in ("a", "b")})

    def test_partial_batch_keeps_previous_study_alert_and_replaces_it_on_recovery(self):
        first = self.invoke("run")["sha256"]
        original = self.requests["gold"]
        self.requests["gold"] = self.requests["gold-2025"]
        second = self.invoke("run")["sha256"]
        self.assertNotEqual(first, second)
        index = read_json(self.folder / "latest-run.json")
        self.assertEqual(index["by_study"], {"gold": first, "nasdaq": second})
        self.invoke("check")
        body = read_json(self.folder / "last-check.json")["body"]
        self.assertIn("Recheck saved run", body["changes"]["gold"])
        self.assertNotIn("Recheck", body["changes"]["nasdaq"])
        self.requests["gold"] = original
        self.invoke("check")
        self.assertNotIn("Recheck", read_json(self.folder / "last-check.json")["body"]["changes"]["gold"])

    def test_maintenance_requires_recent_sealed_record_for_same_checkpoint(self):
        self.invoke("check")
        check = read_json(self.folder / "last-check.json")["body"]
        path = self.fx.root / "status.json"
        now = batch.now()
        status = dict(stage="complete", finished=now.isoformat(), research_authorized=False,
                      verification="verified", issues=["collection_stopped"], acquisition=dict(state="provider_stop"),
                      database=dict(verified=True, projection_key=check["checkpoint"]["projection_key"]),
                      batch_quality=dict(checkpoint=check["checkpoint"], state=check["database_state"],
                                         projection_lag_receipts=check["projection_lag_receipts"]))
        def save(record):
            path.write_bytes(json_bytes(dict(record, verification_digest=world_monitor._seal(record))))
            path.chmod(0o600)

        save(status)
        success = self.invoke("check", "--maintenance-status", path)
        self.assertEqual(success["maintenance"]["collection"], "provider_stop")
        self.assertIn("provider stop", Path(success["readiness"]).read_text().lower())
        for modified in (dict(stage="backups"), dict(finished=(now-timedelta(minutes=101)).isoformat()),
                         dict(finished=(now+timedelta(minutes=5)).isoformat()),
                         dict(batch_quality=dict(status["batch_quality"], projection_lag_receipts=42))):
            save(status | modified)
            with self.assertRaises(ValueError):
                batch._source_status(path, check)
        save(status)
        path.write_bytes(path.read_bytes().replace(b"provider_stop", b"downloading"))
        self.invoke("check", "--maintenance-status", path, exit_code=1)
        self.assertIn("Readiness unavailable", Path(success["readiness"]).read_text())

    def test_audit_rejects_rehashed_ledger_and_changed_inputs_without_simulation(self):
        saved = self.invoke("run")
        row = batch._get(self.folder, saved["sha256"])["results"]["gold"]
        receipt = read_json(self.library / "runs" / (row["id"] + ".json"))
        dataset = explore_inputs.load(self.library / "pins" / receipt["bundle_sha256"])
        plan = self.requests["gold"]
        with patch.object(research_engine, "simulate", side_effect=AssertionError("No simulator")):
            proof = batch.explore_audit.audit_study(dataset, receipt, plan)
            self.assertEqual(proof["result_sha256"], receipt["result_sha256"])
            altered = deepcopy(receipt)
            ledger = altered["result"]["ledgers"]["portfolio"]
            ledger[1]["wealth_usd"] = "10000"
            altered["result"]["summary"]["portfolio"]["ledger_sha256"] = digest(json_bytes(ledger))
            altered["result_sha256"] = digest(json_bytes(altered["result"]))
            with self.assertRaisesRegex(ValueError, "wealth_usd"):
                batch.explore_audit.audit_study(dataset, altered, plan)
            dataset["histories"][0]["prices"][1]["close_price"] = "11"
            with self.assertRaisesRegex(ValueError, "close"):
                batch.explore_audit.audit_study(dataset, receipt, plan)

    def test_render_is_opt_in_and_requires_complete_replay(self):
        saved = self.invoke("run")
        path = Path(saved["results"])
        path.unlink()
        args = ("replay", "--sha256", saved["sha256"])
        self.assertEqual(self.invoke(*args)["independent_accounts"], 4)
        self.assertFalse(path.exists())
        self.invoke(*args, "--render")
        self.assertIn("Matched portfolio", path.read_text())
        path.unlink()
        packet = batch._get(self.folder, saved["sha256"])
        screen = batch._get(self.folder, packet["readiness_sha256"])
        screen["projection_lag_receipts"] += 1
        packet["readiness_sha256"] = batch._put(self.folder, screen)
        changed = batch._put(self.folder, packet)
        self.invoke("replay", "--sha256", changed, "--render", exit_code=1)
        self.assertFalse((self.folder / (changed + ".html")).exists())
