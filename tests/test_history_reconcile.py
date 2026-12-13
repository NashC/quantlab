"""Synthetic acquisition batches, replay, and isolation from snapshot qualification."""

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
from quantlab.history_inventory import review_inventory, stage
from quantlab.history_reconcile import markdown, reconcile
from test_history_inventory import CASH, HEADER
from test_history_qualification import DAYS, END, independent, paired


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "home"
        self.snapshot, _ = capture(self.home, "Marilux", [paired(self.base / "source", ["SPY"])], END)
        self.events = independent(self.base / "events")

    def delivery(self, name, modes, symbol="QQQ", bad=False, shift=False):
        directory = self.base / name
        directory.mkdir()
        for mode in modes:
            filename = f"{symbol}_day_{mode}_{DAYS[0]}_{DAYS[1]}"
            with ZipFile(directory / (filename + ".zip"), "w") as archive:
                low = 0 if bad and mode == "raw" else 9
                close = 11 if shift and mode == "adj" else 10
                archive.writestr(filename + ".csv", "date,open,high,low,close,volume\n"
                                 f"{DAYS[0]},10,11,{low},10,50\n{DAYS[1]},10,11,9,{close},50\n")
        return directory

    def test_replayed_and_new_deliveries_never_supply_each_others_prices(self):
        first, _ = stage(self.home, self.delivery("first", ["raw"]), END)
        second = self.delivery("second", ["adj"])
        cash = self.delivery("cash", [])
        (cash / "QQQ_dividends.csv").write_text(HEADER + CASH)
        args = ["quantlab", "history", "reconcile", self.snapshot, "--events", self.events,
                "--inventory", first, "--marilux", second, "--marilux", cash, "--through", END]
        stream = StringIO()
        with patch.dict(os.environ, QL_HOME=str(self.home)), redirect_stdout(stream), \
                patch("sys.argv", list(map(str, args))):
            main()
        report = json.loads(stream.getvalue())
        ids = list(report["deliveries"])
        self.assertEqual(len(ids), 3)
        self.assertEqual(report, reconcile(self.home, self.snapshot, ids, evidence=self.events))
        self.assertEqual(report["baseline"]["common_returns"], 0)
        self.assertEqual(report["baseline"]["status"], "BLOCKED")
        self.assertFalse(report["research_authorized"])
        self.assertFalse(report["queue"]["QQQ"]["complete_staged_windows"])
        self.assertEqual(report["deliveries"][first], review_inventory(self.home, first, evidence=self.events))
        self.assertIn("missing independent cash", markdown(report))
        self.assertEqual(len(list((self.home / "history/snapshots").iterdir())), 1)

    def test_markdown_replays_identically_after_json_key_sorting(self):
        folder = self.delivery("combined", [])
        for symbol in ("SPY", "BIL"):
            (folder / f"{symbol}_dividends.csv").write_text(HEADER + CASH)
        key, _ = stage(self.home, folder, END)
        report = reconcile(self.home, self.snapshot, [key], evidence=self.events)
        self.assertEqual(markdown(report), markdown(json.loads(json.dumps(report, sort_keys=True))))

    def test_complete_pair_requires_price_and_event_checks(self):
        folder = self.delivery("pair", ["raw", "adj"], shift=True)
        report = reconcile(self.home, self.snapshot, folders=[folder], through=END, evidence=self.events)
        key, = report["deliveries"]
        item = report["deliveries"][key]["funds"]["QQQ"]
        self.assertEqual(item["window_pairs"]["adjacent_returns"], 1)
        self.assertEqual(report["queue"]["QQQ"]["complete_staged_windows"], [key])
        self.assertEqual(item["reconciliation"]["price_flags"][0]["reason"], "inconsistent_ohlc_adjustment")
        self.assertEqual(item["reconciliation"]["independent_events"]["status"], "REVIEW")
        self.assertEqual(report["baseline"]["funds"]["QQQ"]["missing"], 2)
        self.assertEqual(report, reconcile(self.home, self.snapshot, [key], evidence=self.events))
        without = reconcile(self.home, self.snapshot, [key])
        check = without["deliveries"][key]["funds"]["QQQ"]["reconciliation"]
        self.assertEqual(check["independent_events"]["status"], "UNVERIFIED")

    def test_snapshot_overlap_checks_raw_and_adjacent_adjusted_returns(self):
        # Adjusted levels may be anchored differently. A constant ratio cancels.
        unchanged = self.delivery("rebased", ["adj"], symbol="SPY")
        changed = self.delivery("revised", ["raw", "adj"], symbol="SPY", shift=True)
        gapped = self.delivery("invalid", ["raw"], symbol="SPY", bad=True)
        report = reconcile(self.home, self.snapshot, folders=[unchanged, changed, gapped], through=END)
        clean, revised, invalid = [row["funds"]["SPY"]["snapshot_overlap"] for row in report["deliveries"].values()]
        self.assertEqual((clean["raw_dates"], clean["adjusted_intervals"], clean["adjusted_flags"]),
                         (0, 1, []))
        self.assertEqual(revised["raw_dates"], 2)
        self.assertEqual(revised["raw_changes"][0]["fields"], ["open", "high", "low", "close"])
        self.assertEqual(revised["adjusted_flags"], [dict(date=DAYS[1], gap_bp="1000")])
        self.assertEqual((invalid["raw_dates"], invalid["adjusted_intervals"]), (1, 0))
        self.assertIn("1 adjusted return gaps over 1 bp", markdown(report))

    def test_rejected_bar_never_counts_as_pair_or_adjacent_return(self):
        key, _ = stage(self.home, self.delivery("bad", ["raw", "adj"], bad=True), END)
        report = reconcile(self.home, self.snapshot, [key], evidence=self.events)
        item = report["deliveries"][key]["funds"]["QQQ"]
        self.assertEqual(item["window_pairs"]["sessions"], 1)
        self.assertEqual(item["window_pairs"]["adjacent_returns"], 0)
        self.assertFalse(report["queue"]["QQQ"]["complete_staged_windows"])
        self.assertIn("1 invalid", markdown(report))

    def test_invalid_late_input_duplicate_or_cutoff_publishes_nothing(self):
        one = self.delivery("one", ["raw"])
        two = self.delivery("two", ["adj"])
        (two / "unrelated.txt").write_text("not an export")
        for folders, cutoff in (([one, two], END), ([one, one], END), ([one], None),
                                ([one], END.replace(day=30)), ([], None)):
            with self.subTest(folders=folders, cutoff=cutoff), self.assertRaises(ValueError):
                reconcile(self.home, self.snapshot, folders=folders, through=cutoff)
        self.assertFalse((self.home / "history/inventories").exists())

    def test_reject_corrupt_earlier_inventory_before_staging_new_files(self):
        key, receipt = stage(self.home, self.delivery("first", ["raw"]), END)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            reconcile(self.home, self.snapshot, [key, key])
        (self.home / "history/objects" / next(iter(receipt["files"].values()))).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            reconcile(self.home, self.snapshot, [key], [self.delivery("next", ["adj"])], END)
        self.assertEqual([key], [p.name for p in (self.home / "history/inventories").iterdir()])

    def test_cash_only_screen_finds_omitted_payment_without_certifying_splits(self):
        path = self.events / "evidence.json"
        data = json.loads(path.read_bytes())
        qqq = data["funds"]["QQQ"]
        del qqq["splits"]
        qqq["dividends"]["rows"] = [dict(date=DAYS[1], amount="0.5")]
        path.write_text(json.dumps(data))
        for bad in (False, True):
            folder = self.delivery(str(bad), ["raw", "adj"], bad=bad)
            report = reconcile(self.home, self.snapshot, folders=[folder], through=END, evidence=self.events)
            delivery, = report["deliveries"].values()
            checks = delivery["funds"]["QQQ"]["reconciliation"]
            self.assertEqual(checks["independent_events"]["status"], "UNVERIFIED")
            screen = checks["conditional_cash"]
            self.assertEqual(screen["assumption"], "no_simultaneous_split")
            if bad:
                self.assertEqual(screen["skipped"], [DAYS[1]])
                self.assertFalse(screen["flags"])
            else:
                self.assertEqual(screen["checked"], [DAYS[1]])
                self.assertEqual({flag["reason"] for flag in screen["flags"]}, {"factor_gap", "return_gap"})
                self.assertIn("consistent_with_price_only", {flag["diagnostic"] for flag in screen["flags"]})
                case, = screen["comparisons"]
                self.assertEqual(case["adjusted_bp"], "0")
                self.assertEqual(case["economic_bp"], "500")
                self.assertIn("consistent with price only", markdown(report))

    def test_only_matches_using_scheduled_ex_dates_are_provisional(self):
        from quantlab.codec import digest

        folder = self.delivery("vnq", [])
        (folder / "VNQ_dividends.csv").write_text(HEADER + CASH + CASH.replace("05-31", "06-01"))
        file = self.events / "evidence.json"
        evidence = json.loads(file.read_text())
        first = evidence["funds"]["VNQ"]["dividends"]
        first["rows"] = [dict(date=DAYS[1], amount="0.5")]
        later = "2007-06-01"
        for name in ("second.pdf", "dates.pdf"):
            (self.events / name).write_text(name)
        schedule = dict(file="dates.pdf", ex_dates=[later], sha256=digest(b"dates.pdf"),
                        url="https://vanguard.com/dates", received="2007-06-02T00:00:00Z")
        second = dict(first, first=later, through=later, received=schedule["received"], file="second.pdf",
                      url="https://vanguard.com/later", sha256=digest(b"second.pdf"), schedule=schedule,
                      rows=[dict(date=later, amount="0.5")])
        evidence["funds"]["VNQ"]["dividends"] = dict(periods=[first, second])
        file.write_text(json.dumps(evidence))
        key, _ = stage(self.home, folder, END.replace(month=6, day=1))
        cash = review_inventory(self.home, key, evidence=self.events)["funds"]["VNQ"]["dividends"]
        self.assertEqual(cash["matched"], 2)
        self.assertTrue(cash["requires_review"])
        self.assertEqual(cash["provisional_matches"], 1)
