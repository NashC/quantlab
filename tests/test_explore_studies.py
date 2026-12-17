"""Integration checks for a fixed batch, ephemeral monitoring and archive-independent replay."""

import fcntl
from pathlib import Path
import unittest
from unittest.mock import patch

import test_explore as fixtures
from test_explore_readiness import study
from quantlab import explore_studies as batch, explore_variants, research_engine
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

        def once(root, *args):
            scratch.append(root)
            if len(scratch) == 1:
                raise busy
            self.assertFalse(scratch[0].exists())
            return original(root, *args)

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
