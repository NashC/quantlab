"""Exercise the actual v2 producer and offline CLI with a small, private test archive."""

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import cli, explore_inputs, historian, world_clean_dataset, world_database, world_handoff, world_quality
from quantlab.codec import digest, json_bytes
from quantlab.records import read_json, record
from quantlab.world_trade_dates import VINTAGE


class ExplorationTests(unittest.TestCase):
    def setUp(self, *, closes=None):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        source = self.source = self.root / f"{VINTAGE}.sqlite"
        self.database = self.root / "world.duckdb"
        self.quality = self.root / "quality.json.gz"
        self.enterContext(patch.object(world_database, "room"))
        self.enterContext(patch.object(historian, "capacity", return_value={"restore_bytes": 0}))
        archive = historian.connection(source, create=True)
        self.addCleanup(archive.close)

        def save(job, rows):
            data = json_bytes(rows)
            stamp = f"2025-12-29T01:00:{archive.total_changes:02d}+00:00"
            historian.save(archive, job, dict(job=job, status="ok", sha256=digest(data),
                                              reserved=stamp, received=stamp), data)

        clock = datetime.fromisoformat("2025-12-30T01:00:00+00:00")
        with patch.object(historian, "now", return_value=clock):
            save("exchanges", [dict(Code="US")])
            save("delisted US", [])
            symbols = ("QQQ", "BIL", "GAP", "PART", "ZERO", "BAD")
            save("active US", [dict(Code=s, Isin=f"US{i:010}", Name=s, Type="ETF", Exchange="NASDAQ",
                                    Currency="USD") for i, s in enumerate(symbols)])
            for symbol in symbols:
                dates = ("03-31", "04-02") if symbol == "GAP" else ("03-31", "04-01", "04-02")
                bars = [dict(date="2025-"+day, open=10, high=10, low=10,
                             close=10, adjusted_close=10, volume=100) for day in dates]
                if closes and symbol in closes:
                    for row, price in zip(bars, closes[symbol], strict=True):
                        row.update(open=price, high=price, low=price, close=price, adjusted_close=price)
                if symbol in ("ZERO", "BAD"):
                    bars.insert(0, dict(date="2025-03-28", open=0, high=0, low=0, close=0,
                                        adjusted_close=0, volume=0 if symbol == "ZERO" else -1))
                save(f"eod US {symbol}", bars)
                save(f"div US {symbol}", [])
                if symbol != "PART":
                    save(f"splits US {symbol}", [])
            world_database.refresh(source, self.database)
            proof = world_database.refresh(source, self.database, verify=True)
            report, index = world_quality.build(self.database, source, proof=proof)
            world_quality.write_snapshot(self.quality, report, index)
        self.inputs = ["--database", self.database, "--quality-snapshot", self.quality]
        self.window = ["--start", "2025-03-31", "--through", "2025-04-02"]

    def invoke(self, *args, exit_code=0):
        out, error = StringIO(), StringIO()
        with patch.object(sys, "argv", ["quantlab", "explore", *map(str, args)]), \
                redirect_stdout(out), redirect_stderr(error):
            try:
                cli.main()
                status = 0
            except SystemExit as exc:
                status = exc.code
        self.assertEqual(status, exit_code, error.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else error.getvalue()

    def test_search_then_pin_and_run_after_live_files_move(self):
        report = self.root / "search.json"
        summary = self.invoke("search", *self.inputs, *self.window, "--out", report)
        self.assertEqual((summary["candidates"], summary["examined"]), (2, 6))
        self.assertEqual(summary["candidate_population"], {"active": 2})
        self.assertEqual(read_json(report)["exclusion_counts"]["missing split_rows response"], 1)
        found = {row["code"]: row for row in read_json(report)["instruments"]}
        self.assertEqual(found["GAP"]["missing_sessions"], 1)
        self.assertIsNone(found["PART"]["split_rows"])
        self.assertEqual(found["BIL"]["split_rows"], 0)
        scoped = self.root / "filtered.json"
        self.invoke("search", *self.inputs, *self.window, "--symbols", "QQQ", "MISSING", "--out", scoped, exit_code=2)
        self.assertEqual(read_json(scoped)["unavailable"], ["MISSING"])
        self.assertEqual(read_json(scoped)["examined"], 1)
        subset = self.root / "subset.json"
        selected = self.invoke("search", *self.inputs, *self.window, "--symbols", "QQQ", "BIL", "--out", subset)
        self.assertEqual(selected["state"], "READY")
        self.assertEqual(selected["common_sessions"], 3)
        args = ["pin", *self.inputs, "--address", "US:BIL", "--address", "US:QQQ", "--out", self.root]
        bundle = self.invoke(*args)["bundle"]
        self.assertEqual(bundle, self.invoke(*args)["bundle"])
        self.database.rename(self.root / "later.duckdb")
        self.quality.unlink()
        result = self.root / "run.json"
        with patch("quantlab.explore._provenance", return_value={"commit": "fixture"}):
            self.invoke("run", "--bundle", bundle, *self.window, "--out", result)
        saved = read_json(result)
        self.assertFalse(saved["research_authorized"])
        self.assertEqual(saved["state"], "EXPLORATORY")
        self.assertEqual(saved["result_sha256"], digest(json_bytes(saved["result"])))
        ledger = saved["result"]["ledgers"]["reset"]
        self.assertEqual([row["action"] for row in ledger], ["entry", "rebalance", "hold"])
        self.assertEqual(saved["result"]["summary"]["reset"]["ledger_sha256"], digest(json_bytes(ledger)))

    def test_gap_blocks_scoring_and_incomplete_history_fails_pin(self):
        args = ["pin", *self.inputs, "--out", self.root]
        self.invoke(*args, "--address", "US:PART", exit_code=1)
        bundle = self.invoke(*args, "--address", "US:GAP")["bundle"]
        target = self.root / "blocked.json"
        with patch("quantlab.explore._provenance", return_value={}), patch("quantlab.research_engine.simulate") as sim:
            self.invoke("run", "--bundle", bundle, *self.window, "--out", target, exit_code=2)
            sim.assert_not_called()
        report = read_json(target)
        self.assertNotIn("result", report)
        self.assertEqual(report["common_sessions"], ["2025-03-31", "2025-04-02"])
        self.assertEqual(report["instruments"]["US:GAP"]["missing_sessions"], ["2025-04-01"])

    def test_pin_rejects_resealed_row_changes_version_and_mixed_checkpoints(self):
        quality = world_quality.read_snapshot(self.quality)
        original = world_clean_dataset.build(self.database, quality["report"], ["US:QQQ"])
        for key in ("version", "checkpoint", "row", "cleaning"):
            dataset = json.loads(json_bytes(original))
            body = dataset["body"]
            if key == "version":
                body["dataset_version"] = 1
            elif key == "cleaning":
                body["all_zero_bar_rule_version"] = True
            elif key == "checkpoint":
                body["checkpoint"]["responses"] += 1
            else:
                body["histories"][0]["prices"][0]["ordinal"] += 1
            dataset["sha256"] = digest(json_bytes(body))
            source = self.source = self.root / f"{key}.json"
            record(source, dataset)
            with self.subTest(key=key), self.assertRaises(ValueError):
                explore_inputs.pin(self.database, self.quality, self.root, dataset_path=source)
        self.assertEqual(list(self.root.glob("*/manifest.json")), [])

    def test_offline_bundle_requires_original_bytes_of_both_files(self):
        dataset = self.root / "existing.json"
        quality = world_quality.read_snapshot(self.quality)
        record(dataset, world_clean_dataset.build(self.database, quality["report"], ["US:QQQ"]))
        bundle = explore_inputs.pin(self.database, self.quality, self.root, dataset_path=dataset)
        for name in ("dataset.json", "quality.json.gz", "manifest.json"):
            file = bundle / name
            data = file.read_bytes()
            file.write_bytes(data + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                explore_inputs.load(bundle)
            file.write_bytes(data)

    def test_scoped_search_applies_cleaning_before_blocking(self):
        def search(symbol, start, exit_code):
            path = self.root / f"{symbol}-{start}.json"
            summary = self.invoke("search", *self.inputs, "--symbols", symbol, "--start", start,
                                  "--through", "2025-04-02", "--out", path, exit_code=exit_code)
            return summary, read_json(path)

        ready, report = search("ZERO", "2025-03-31", 0)
        self.assertEqual(ready["state"], "READY")
        self.assertEqual(report["panel"]["checkpoint"], report["checkpoint"])
        self.assertEqual(report["panel"]["instruments"]["US:ZERO"]["source_screen"], "BLOCK")
        blocked, report = search("ZERO", "2025-03-28", 2)
        self.assertIn("US:ZERO", blocked["blockers"])
        self.assertEqual(report["panel"]["instruments"]["US:ZERO"]["missing_sessions"], ["2025-03-28"])
        self.assertIn("US:PART", search("PART", "2025-03-31", 2)[0]["blockers"])
        self.assertIn("US:BAD", search("BAD", "2025-03-31", 2)[0]["blockers"])

    def test_projection_errors_remain_operational_errors(self):
        output = self.root / "error.json"
        with patch.object(world_clean_dataset, "build", side_effect=ValueError("Projection table checks failed")):
            error = self.invoke("search", *self.inputs, *self.window, "--symbols", "QQQ", "--out", output,
                                exit_code=1)
        self.assertIn("Projection table checks failed", error)
        self.assertFalse(output.exists())

    def test_direct_handoff_needs_independent_digest_and_checks_both_files_offline(self):
        folder = self.root / "handoff"
        self.source.chmod(0o600)
        expected = world_handoff.pin(self.source, self.database, ["US:QQQ", "US:BIL"], folder)
        args = ["--bundle", folder, *self.window]
        self.database.rename(self.root / "moved.duckdb")
        output = self.root / "report.json"
        self.invoke("check", *args, "--out", output, exit_code=1)
        self.invoke("check", *args, "--handoff-sha256", "0"*64, "--out", output, exit_code=1)
        self.assertFalse(output.exists())
        args.extend(["--handoff-sha256", expected])
        with patch("quantlab.explore._provenance", return_value={}):
            self.invoke("run", *args, "--out", output)
        receipt = read_json(output)
        self.assertEqual(receipt["input_format"], "d5_handoff")
        self.assertEqual(receipt["bundle_sha256"], expected)
        self.assertEqual(receipt["projection_lag_receipts"], 0)
        self.assertFalse(receipt["research_authorized"])
        for name in ("cleaned-dataset.json", "batch-quality.json.gz", "manifest.json"):
            file = folder / name
            original = file.read_bytes()
            file.write_bytes(original + b" ")
            refused = self.root / "refused.json"
            self.invoke("run", *args, "--out", refused, exit_code=1)
            self.assertFalse(refused.exists())
            file.write_bytes(original)
