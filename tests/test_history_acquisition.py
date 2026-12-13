"""Only invented files and a disposable download database enter these tests."""

import json
import os
import sqlite3
import tempfile
import tomllib
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture, verify
from quantlab.history_acquisition import plan, prepare, scan
from quantlab.history_inventory import stage, review_inventory

END = date(2007, 6, 1)


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.folder = self.base / "downloads"
        self.folder.mkdir()
        self.out = self.base / "prepared"
        self.home = self.base / "archive"
        self.receipt = self.base / "receipt.json"
        self.raw = self.export("raw")
        self.adj = self.export("adj")

    def export(self, mode, symbols=("SPY", "BIL"), first="2007-05-31", change=0):
        target = self.folder / f'{"_".join(symbols)}_day_{mode}_{first}_2007-06-01.zip'
        with ZipFile(target, "w") as zipfile:
            for i, symbol in enumerate(symbols):
                price = {"SPY": 10, "IEF": 20, "BIL": 30}[symbol]
                zipfile.writestr(f"{symbol}_day_{mode}_{first}_2007-06-01.csv",
                                 "date,open,high,low,close,volume\n"
                                 f"2007-05-31,{price},40,1,{price},100\n"
                                 f"2007-06-01,{price},40,1,{price + change},100\n")
        return target

    def reviewed(self, symbols=("SPY", "BIL"), chrome=None):
        draft, _ = scan(self.folder, symbols, END, chrome)
        self.assertEqual(draft["issues"], [])
        if not chrome:
            for name, row in draft["files"].items():
                self.assertIsNone(row["retrieved_at_utc"])
                row["retrieved_at_utc"] = "2007-06-01T20:01:00Z" if "_raw_" in name else "2007-06-01T20:05:00Z"
        draft.update(confirmed_originals_times_and_settings=True, terms_reviewed_on="2007-06-01")
        return draft

    def write(self, draft, chrome=None):
        self.receipt.write_text(json.dumps(draft))
        return prepare(self.folder, self.receipt, self.out, self.home, chrome)

    def test_plan_before_download_uses_fund_start_and_exchange_clock_without_archive(self):
        out = StringIO()
        with patch.dict(os.environ, QL_HOME=""), redirect_stdout(out), patch("sys.argv", [
                "quantlab", "history-acquire", "plan", "--start", "2003-09-10",
                "--through", "2026-12-14", "--symbols", "SPY", "IEF", "BIL"]):
            main()
        result = json.loads(out.getvalue())
        self.assertEqual(result["expected"]["BIL"]["first"], "2007-05-30")
        self.assertEqual({k: v["paired"] for k, v in result["expected"].items()},
                         {"BIL": 4918, "IEF": 5853, "SPY": 5853})
        self.assertEqual(result["close_utc"], "2026-12-14T21:00:00+00:00")
        self.assertEqual(result["next_open_utc"], "2026-12-15T14:30:00+00:00")
        self.assertFalse(result["research_authorized"])
        short = plan(["SPY"], date(2026, 11, 26), date(2026, 11, 27))
        self.assertEqual(short["close_utc"], "2026-11-27T18:00:00+00:00")
        self.assertEqual(short["expected"]["SPY"]["paired"], 1)
        for symbols, cutoff in [(["SPY"], date(2026, 12, 13)), (["SPY"] * 2, END),
                                (["SPY", "IEF", "BIL", "QQQ", "TLT", "GLD"], END)]:
            with self.assertRaises(ValueError):
                plan(symbols, date(2007, 5, 30), cutoff)

    def test_plan_rejects_short_but_otherwise_matching_pair_and_changed_counts(self):
        path = self.base / "plan.json"
        draft = self.reviewed()
        self.receipt.write_text(json.dumps(draft))
        expected = plan(["SPY", "BIL"], date(2007, 5, 31), END)
        changed = json.loads(json.dumps(expected))
        changed["expected"]["BIL"]["paired"] += 1
        for invalid in [plan(["BIL", "SPY"], date(2007, 5, 30), END), changed, plan(["SPY"], END, END)]:
            path.write_text(json.dumps(invalid))
            with self.assertRaisesRegex(ValueError, "planned group|Plan differs"):
                prepare(self.folder, self.receipt, self.out, self.home, plan_path=path)
            self.assertFalse(self.out.exists())
        path.write_text(json.dumps(expected))
        out = StringIO()
        with redirect_stdout(out), patch("sys.argv", [
                "quantlab", "history-acquire", "scan", "--downloads", str(self.folder), "--through",
                END.isoformat(), "--symbols", "SPY", "BIL", "--plan", str(path)]):
            main()
        self.assertEqual(json.loads(out.getvalue())["issues"], [])
        result = prepare(self.folder, self.receipt, self.out, self.home, plan_path=path)
        self.assertEqual(result["bundles"], ["BIL_SPY"])

    def test_plan_follows_review_and_is_rebuilt_from_originals_on_replay(self):
        path = self.base / "plan.json"
        expected = plan(["SPY", "BIL"], date(2007, 5, 31), END)
        path.write_text(json.dumps(expected))
        scanned, _ = scan(self.folder, ["SPY", "BIL"], END, plan_path=path)
        identity = digest(json_bytes(expected))
        self.assertEqual(scanned["plan_sha256"], identity)
        draft = dict(self.reviewed(), plan_sha256=identity)
        with self.assertRaisesRegex(ValueError, "original --plan"):
            self.write(draft)
        self.receipt.write_text(json.dumps(dict(draft, plan_sha256="a" * 64)))
        with self.assertRaisesRegex(ValueError, "Receipt differs"):
            prepare(self.folder, self.receipt, self.out, self.home, plan_path=path)
        self.receipt.write_text(json.dumps(draft))
        prepare(self.folder, self.receipt, self.out, self.home, plan_path=path)
        path.unlink()
        group = self.out / "BIL_SPY"
        key, original = capture(self.home, "Marilux", [group], END)
        raw = self.out / "acquisition.json"
        config = group / "bundle.toml"
        old = digest(raw.read_bytes())
        draft["coverage"]["SPY"]["paired"] = 999
        raw.write_bytes(json_bytes(draft))
        config.write_text(config.read_text().replace(old, digest(raw.read_bytes())))
        with self.assertRaisesRegex(ValueError, "Planned acquisition"):
            capture(self.home, "Marilux", [group], END)
        self.assertEqual(verify(self.home, key), original)

    def test_cli_missing_pair_reports_issues_and_never_touches_archive(self):
        self.raw.unlink()
        out = StringIO()
        with patch.dict(os.environ, QL_HOME=""), redirect_stdout(out), patch("sys.argv", [
                "quantlab", "history-acquire", "scan", "--downloads", str(self.folder), "--through",
                END.isoformat(), "--symbols", "BIL", "SPY"]), self.assertRaises(SystemExit) as exit:
            main()
        self.assertEqual(exit.exception.code, 2)
        self.assertIn("Match raw and adjusted", str(json.loads(out.getvalue())["issues"]))

    def test_disjoint_groups_prepare_and_replay_stage_and_import(self):
        self.export("raw", ("IEF",))
        self.export("adj", ("IEF",))
        for name in ("unrelated.zip", "QQQ_day_raw_2007-05-31_2007-06-01.zip",
                     self.raw.name.replace("06-01", "06-04")):
            (self.folder / name).write_bytes(b"ignore these")
        draft = self.reviewed(["SPY", "IEF", "BIL"])
        result = self.write(draft)
        self.assertFalse(self.home.exists())
        self.assertEqual(result["bundles"], ["BIL_SPY", "IEF"])
        self.assertEqual(result["acquisition_sha256"], digest((self.out / "acquisition.json").read_bytes()))
        self.assertEqual((self.out / "delivery" / self.adj.name).read_bytes(), self.adj.read_bytes())
        self.assertFalse(result["research_authorized"])
        bundle = self.out / "BIL_SPY" / "bundle.toml"
        self.assertEqual(bundle.stat().st_mode & 0o777, 0o600)
        meta = tomllib.loads(bundle.read_text())
        self.assertLess(meta["raw_retrieved_at_utc"], meta["retrieved_at_utc"])
        self.assertEqual(meta["adjusted_retrieved_at_utc"], meta["retrieved_at_utc"])
        key, _ = stage(self.home, self.out / result["stage"], END)
        self.assertEqual(len(review_inventory(self.home, key)["files"]), 4)
        key, _ = capture(self.home, "Marilux", [self.out / name for name in result["bundles"]], END)
        self.assertEqual(verify(self.home, key)["sources"][0]["retrieval_basis"], "owner_reported")
        with self.assertRaises(FileExistsError):
            self.write(draft)

    def test_unknown_early_late_or_mixed_retrieval_days_block_preparation(self):
        draft = self.reviewed()
        for stamp in (None, "2007-06-01T20:10:00", "2007-06-01T19:59:59Z",
                      "2007-06-04T13:30:00Z", "2007-06-02T05:00:00Z"):
            draft["files"][self.adj.name]["retrieved_at_utc"] = stamp
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                self.write(draft)
            self.assertFalse(self.out.exists())
        draft["files"][self.adj.name]["retrieved_at_utc"] = "2007-06-02T01:00:00Z"
        self.write(draft)  # Same New York day even across UTC midnight.

    def test_both_hash_and_owner_review_required(self):
        draft = self.reviewed()
        draft["confirmed_originals_times_and_settings"] = False
        with self.assertRaisesRegex(ValueError, "Confirm"):
            self.write(draft)
        draft = self.reviewed()
        draft["settings"]["adjusted_adjustment"] = "first_day"
        with self.assertRaisesRegex(ValueError, "settings"):
            self.write(draft)
        draft = self.reviewed()
        with ZipFile(self.raw, "a") as z:
            z.comment = b"changed"
        with self.assertRaisesRegex(ValueError, "differs"):
            self.write(draft)
        self.assertFalse(self.out.exists())

    def test_mismatched_anchor_ranges_and_missing_price_files(self):
        self.export("adj", change=1)
        draft, _ = scan(self.folder, ["SPY", "BIL", "IEF"], END)
        self.assertIn("terminal_anchor_mismatch", str(draft["issues"]))
        self.assertIn("Missing both exports for IEF", draft["issues"])
        self.adj.unlink()
        self.export("adj", first="2007-05-30")
        draft, _ = scan(self.folder, ["SPY", "BIL"], END)
        self.assertFalse(draft["pairs"])
        self.assertIn("Match raw and adjusted", str(draft["issues"]))

    def test_duplicate_downloads_and_symlinks_rejected(self):
        copy = self.folder / self.raw.name.replace(".zip", " (1).zip")
        copy.write_bytes(self.raw.read_bytes())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.reviewed()
        copy.unlink()
        self.raw.unlink()
        self.raw.symlink_to(self.adj)
        with self.assertRaisesRegex(ValueError, "regular"):
            self.reviewed()

    def test_chrome_targets_only_exact_paths_and_rechecks_receipt_without_exposing_urls(self):
        history = self.base / "History"
        with closing(sqlite3.connect(history, isolation_level=None)) as db:
            db.execute("CREATE TABLE downloads(id, current_path, target_path, start_time, end_time, "
                       "received_bytes, total_bytes, hash, state)")
            db.execute("CREATE TABLE downloads_url_chains(id, chain_index, url)")
            for key, path in enumerate((self.raw, self.adj, history)):
                size = path.stat().st_size
                end = 11644473600000000 + 1180728300 * 1000000
                db.execute("INSERT INTO downloads VALUES (?,?,?,?,?,?,?,?,1)",
                           (key, str(path), str(path), end - 1, end, size, size, b""))
                db.execute("INSERT INTO downloads_url_chains VALUES (?,0,?)",
                           (key, "https://marilux.dev/data?private" if key < 2 else "https://other.invalid"))
            draft = self.reviewed(chrome=history)
            self.assertNotIn("private", json.dumps(draft))
            self.assertEqual(draft["files"][self.adj.name]["retrieved_at_utc"], "2007-06-01T20:05:00+00:00")
            db.execute("UPDATE downloads SET start_time=start_time-600000000 WHERE id=1")
            with self.assertRaisesRegex(ValueError, "session window"):
                self.reviewed(chrome=history)
            db.execute("UPDATE downloads SET start_time=end_time-1, end_time=end_time+1 WHERE id=1")
            with self.assertRaisesRegex(ValueError, "differs"):
                self.write(draft, history)
            db.execute("UPDATE downloads_url_chains SET url='https://marilux.dev.evil.invalid/?private' WHERE id=0")
            with self.assertRaisesRegex(ValueError, "origin"):
                self.reviewed(chrome=history)
            db.execute("INSERT INTO downloads SELECT * FROM downloads WHERE id=0")
            with self.assertRaisesRegex(ValueError, "unambiguous"):
                self.reviewed(chrome=history)

    def test_prepared_capture_verifies_receipt_files_and_clocks_then_replays_offline(self):
        self.write(self.reviewed())
        group = self.out / "BIL_SPY"
        receipt = self.out / "acquisition.json"
        config = group / "bundle.toml"
        price = group / self.raw.name
        for path, change in ((price, lambda b: b + b"changed"),
                             (config, lambda b: b.replace(b"20:01", b"19:59")),
                             (receipt, lambda b: b.replace(b"2007-06-01T20:01", b"2007-06-01T20:02"))):
            original = path.read_bytes()
            path.write_bytes(change(original))
            with self.subTest(file=path.name), self.assertRaisesRegex(ValueError, "reviewed acquisition"):
                capture(self.home, "Marilux", [group], END)
            path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "cutoff"):
            capture(self.home, "Marilux", [group], date(2007, 6, 4))
        pending = receipt.with_name("pending.json")
        receipt.rename(pending)
        with self.assertRaisesRegex(ValueError, "acquisition.json"):
            capture(self.home, "Marilux", [group], END)
        pending.rename(receipt)
        key, result = capture(self.home, "Marilux", [group], END)
        sha = result["sources"][0]["files"]["acquisition.json"]
        receipt.unlink()
        self.assertEqual(verify(self.home, key), result)
        (self.home / "history" / "objects" / sha).write_bytes(b"changed receipt")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify(self.home, key)

    def test_shared_gap_is_visible_before_preparation(self):
        self.raw.unlink()
        self.adj.unlink()
        for mode in ("adj", "raw"):
            name = f"SPY_day_{mode}_2007-05-30_2007-06-01"
            with ZipFile(self.folder / (name + ".zip"), "w") as z:
                z.writestr(name + ".csv", "date,open,high,low,close,volume\n"
                           "2007-05-30,10,10,10,10,100\n2007-06-01,11,11,11,11,100\n")
        result, _ = scan(self.folder, ["SPY"], END)
        self.assertIn("missing paired sessions from 2007-05-31", str(result["issues"]))

    def test_truncated_opening_cannot_be_confirmed_even_when_both_sides_match(self):
        self.raw.unlink()
        self.adj.unlink()
        for mode in ("raw", "adj"):
            self.export(mode, first="2007-05-30")
        draft, _ = scan(self.folder, ["SPY", "BIL"], END)
        self.assertIn("SPY missing requested opening session 2007-05-30", draft["issues"])
        self.assertIn("BIL missing requested opening session 2007-05-30", draft["issues"])
        draft.update(issues=[], confirmed_originals_times_and_settings=True, terms_reviewed_on="2007-06-01")
        for entry in draft["files"].values():
            entry["retrieved_at_utc"] = "2007-06-01T20:05:00Z"
        with self.assertRaisesRegex(ValueError, "differs"):
            self.write(draft)
        self.assertFalse(self.out.exists())

    def test_repeated_fund_histories_are_flagged_during_scan(self):
        for mode, path in (("raw", self.raw), ("adj", self.adj)):
            with ZipFile(path, "w") as archive:
                for symbol in ("SPY", "BIL"):
                    archive.writestr(f"{symbol}_day_{mode}_2007-05-31_2007-06-01.csv",
                                     "date,open,high,low,close,volume\n"
                                     "2007-05-31,10,10,10,10,100\n2007-06-01,11,11,11,11,100\n")
        draft, _ = scan(self.folder, ["SPY", "BIL"], END)
        self.assertIn("Repeated price and volume history across BIL, SPY", draft["issues"])
