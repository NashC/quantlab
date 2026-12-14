"""Synthetic partial deliveries, immutable staging, qualification and private HTML."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.cli import main
from quantlab.history import capture
from quantlab.codec import digest
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import check_staged_sources, review_inventory, stage
from quantlab.history_sources import _group
from test_history_qualification import END, independent, paired

NAME = "QQQ_day_raw_2007-05-30_2007-05-31.zip"
HEADER = "ex_date,pay_date,cash_amount,split_adjusted_amount,adjustment_factor,special\n"
CASH = "2007-05-31,2007-06-04,0.5,0.5,0.995,0\n"


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.folder = self.base / "delivery"
        self.home = self.base / "home"
        self.folder.mkdir()
        self.prices = self.folder / NAME
        self.dividends = self.folder / "QQQ_dividends.csv"
        self.dividends.write_text(HEADER + CASH)
        with ZipFile(self.prices, "w") as archive:
            archive.writestr(NAME.replace(".zip", ".csv"),
                             "date,open,high,low,close,volume\n2007-05-30,9,10,0,9,8\n2007-05-31,9,10,8,9,8\n")

    def invoke(self, *args, code=0):
        out = StringIO()
        with patch.dict(os.environ, QL_HOME=str(self.home)), redirect_stdout(out), \
                patch("sys.argv", ["quantlab", "history", *map(str, args)]):
            if code:
                with self.assertRaises(SystemExit) as error:
                    main()
                self.assertEqual(error.exception.code, code)
            else:
                main()
        return out.getvalue()

    def test_stage_retains_bad_bar_while_strict_parser_rejects_it(self):
        result = json.loads(self.invoke("stage", "--marilux", self.folder, "--through", END))
        self.assertIn(result["inventory"], self.invoke("list", "--staged"))
        self.assertEqual(self.invoke("list"), "")
        self.assertEqual(result["funds"]["QQQ"]["raw"]["invalid_bars"], ["2007-05-30"])
        self.assertEqual(result["funds"]["QQQ"]["dividends"]["rows"], 1)
        self.assertIsNone(result["funds"]["GLD"]["dividends"])
        with self.assertRaisesRegex(ValueError, "Invalid raw OHLC"):
            _group(NAME, self.prices.read_bytes(), "raw")

    def test_standalone_verify_counts_only_usable_sessions_and_proves_cash_scope(self):
        key, _ = stage(self.home, self.folder, END)
        self.dividends.unlink()
        self.prices.unlink()
        events = independent(self.base / "events")
        result = json.loads(self.invoke("verify", key, "--staged", "--events", events))
        self.assertEqual(result["purpose"], "unqualified_delivery")
        self.assertNotIn("status", result)
        self.assertEqual(result["inventory"], key)
        fund = result["funds"]["QQQ"]
        self.assertEqual([fund["raw"]["window_" + k] for k in ("sessions", "missing", "invalid", "usable")],
                         [2, 0, 1, 1])
        cash = fund["dividends"]
        self.assertEqual(cash["compared_first"], END.isoformat())
        self.assertEqual((cash["compared"], cash["matched"], cash["missing_independent"]), (1, 0, 1))
        self.assertFalse(cash["requires_review"])
        with patch("sys.stderr", StringIO()):
            self.invoke("verify", key, "--events", events, code=1)
            self.invoke("verify", key, "--staged", "--current", code=2)

    def test_pair_counts_use_intersection_and_adjacent_calendar_dates(self):
        days = ["2007-05-30", "2007-05-31", "2007-06-01", "2007-06-04", "2007-06-05"]
        self.prices.unlink()
        for mode, invalid in [("raw", days[1]), ("adj", days[3])]:
            name = f"QQQ_day_{mode}_{days[0]}_{days[-1]}.zip"
            with ZipFile(self.folder / name, "w") as archive:
                archive.writestr(name.replace(".zip", ".csv"), "date,open,high,low,close,volume\n" + "".join(
                    f"{day},9,10,{0 if day == invalid else 8},9,8\n" for day in days))
        key, _ = stage(self.home, self.folder, END.replace(month=6, day=5))
        funds = review_inventory(self.home, key)["funds"]
        self.assertEqual(funds["QQQ"]["raw"]["window_usable"], 4)
        self.assertEqual(funds["QQQ"]["adj"]["window_usable"], 4)
        self.assertEqual(funds["QQQ"]["window_pairs"], dict(sessions=3, expected_sessions=5,
                         adjacent_returns=0, expected_returns=4, first_unpaired=days[1]))
        self.assertEqual(funds["SPY"]["window_pairs"]["sessions"], 0)

    def test_renamed_csv_from_inside_staged_zip_cannot_verify_actions(self):
        key, _ = stage(self.home, self.folder, END)
        events = independent(self.base / "events")
        record = json.loads((events / "evidence.json").read_text())
        cash = record["funds"]["QQQ"]["dividends"]
        with ZipFile(self.prices) as archive:
            original = archive.read(archive.namelist()[0])
        (events / cash["file"]).write_bytes(original)
        cash["sha256"] = digest(original)
        (events / "evidence.json").write_text(json.dumps(record))
        _, _, ledgers = _read_evidence(events, {"provider": "Marilux"})
        with self.assertRaisesRegex(ValueError, "staged provider"):
            check_staged_sources(self.home, ledgers, key)
        with self.assertRaisesRegex(ValueError, "staged provider"):
            review_inventory(self.home, key, evidence=events)

    def test_staged_provider_cannot_corroborate_issuer_schedule(self):
        key, _ = stage(self.home, self.folder, END)
        events = independent(self.base / "events")
        file = events / "evidence.json"
        record = json.loads(file.read_text())
        qqq = record["funds"]["QQQ"]
        cash = qqq["dividends"]
        (events / "dates.csv").write_bytes(self.dividends.read_bytes())
        schedule = dict(file="dates.csv", received=cash["received"], url="https://invesco.com/dates",
                        sha256=digest(self.dividends.read_bytes()), ex_dates=[END.isoformat()])
        cash.update(rows=[dict(date=END.isoformat(), amount="0.5")], schedule=schedule)
        qqq["dividends"] = dict(periods=[cash])
        file.write_text(json.dumps(record))
        _, _, ledgers = _read_evidence(events, {"provider": "Marilux"})
        with self.assertRaisesRegex(ValueError, "staged provider"):
            check_staged_sources(self.home, ledgers, key)
        with self.assertRaisesRegex(ValueError, "staged provider"):
            review_inventory(self.home, key, evidence=events)

    def test_outer_symbol_adjustment_and_member_ranges_cannot_contradict_contents(self):
        original = self.prices.read_bytes()
        for name, mode in [(NAME.replace("QQQ", "TLT"), "raw"), (NAME, "adj"),
                           (NAME.replace("05-30", "05-31"), "raw"), (NAME.replace("QQQ", "QQQ_etc"), "raw"),
                           (NAME.replace("05-31", "06-01"), "raw")]:
            with self.subTest(name=name, mode=mode), self.assertRaisesRegex(ValueError, "label"):
                _group(name, original, mode)

    def test_staging_never_fills_gaps_and_html_is_private_exclusive(self):
        key, _ = capture(self.home, "Marilux", [paired(self.base / "bundle", ["SPY"])], END)
        delivery, _ = stage(self.home, self.folder, END)
        args = [key, "--events", independent(self.base / "events"), "--inventory", delivery]
        result = json.loads(self.invoke("qualify", *args, code=2))
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["panel"]["common_sessions"], 0)
        self.assertEqual(result["current_assessment"]["funds_present"], 1)
        flags = result["inventory"]["funds"]["QQQ"]["dividends"]["flags"]
        self.assertEqual(flags, [dict(date="2007-05-31", reason="missing_independent_cash",
                                     reported="0.5", independent=None)])
        page = self.base / "quality.html"
        self.invoke("dashboard", *args, "--out", page)
        self.assertEqual(page.stat().st_mode & 0o777, 0o600)
        self.assertIn("Invalid bar · 2007-05-30", page.read_text())
        self.assertIn("missing independent cash", page.read_text())
        for target in (page, self.home / "unsafe.html", self.base / "bad.txt"):
            with redirect_stdout(StringIO()), patch("sys.stderr", StringIO()):
                self.invoke("dashboard", *args, "--out", target, code=1)

    def test_inventory_replay_blocks_tampering_and_mixed_cutoff(self):
        key, _ = capture(self.home, "Marilux", [paired(self.base / "bundle")], END)
        events = independent(self.base / "events")
        self.assertEqual(json.loads(self.invoke("qualify", key, "--events", events))["status"], "PASS")
        delivery, original = stage(self.home, self.folder, END)
        self.dividends.write_text("changed")
        args = ["qualify", key, "--inventory", delivery]
        self.invoke(*args, code=2)
        path = self.home / "history" / "objects" / original["files"][self.dividends.name]
        path.write_text("tampered")
        with patch("sys.stderr", StringIO()) as errors:
            self.invoke(*args, code=1)
            self.assertIn("hash mismatch", errors.getvalue())
        self.dividends.unlink()
        with self.assertRaisesRegex(ValueError, "cutoff"):
            stage(self.home, self.folder, END.replace(month=6, day=1))

    def test_reject_duplicate_or_invalid_actions_and_unrelated_files(self):
        for content in (HEADER, HEADER + CASH * 2, HEADER + CASH.replace("0.5,", "NaN,"),
                        HEADER + CASH.replace("2007-05-31", "2007-05-27"), HEADER + CASH.replace("0.995", "1.2")):
            self.dividends.write_text(content)
            with self.assertRaises(ValueError):
                stage(self.home, self.folder, END)
        self.dividends.write_text(HEADER + CASH)
        (self.folder / "notes.txt").write_text("private")
        with self.assertRaisesRegex(ValueError, "daily ZIPs"):
            stage(self.home, self.folder, END)
