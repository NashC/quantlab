"""Offline split review on synthetic XNYS receipts and reviewed documents."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.split_review import main, review_splits
from test_history import eodhd, marilux

START, DAY, END = date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)


class SplitReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def ledger(self, symbol="QQQ", first=DAY, last=END, *, events=(), raw=None):
        folder = self.base / str(len(list(self.base.iterdir())))
        folder.mkdir()
        doc = folder / "events.csv"
        doc.write_bytes(raw or b"synthetic split document " + folder.name.encode())
        host = "invesco" if symbol == "QQQ" else "ssga"
        record = dict(first=str(first), through=str(last), received=f"{last}T23:00:00Z",
                      file=doc.name, sha256=digest(doc.read_bytes()), basis="new_per_old",
                      url=f"https://www.{host}.com/test",
                      rows=[dict(date=str(day), ratio=value) for day, value in events])
        (folder / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds={symbol: dict(splits=record)})))
        return folder

    def feed(self, name="vendor", *, flagged=False):
        folder = self.base / name
        folder.mkdir()
        eodhd(folder)
        path = folder / "receipt.json"
        receipt = json.loads(path.read_text())
        if flagged:
            receipt.update(status="review", flags=["QQQ-eod.json"])
        receipt["capture_id"] = name
        path.write_bytes(json_bytes(receipt))
        return folder

    def check(self, *folders, **overrides):
        scope = dict(symbols=["QQQ"], start=START, through=END)
        return review_splits(folders, **(scope | overrides))

    def test_corroboration_counts_publishers_and_excludes_opening_close(self):
        first, second = self.feed(), self.feed("again")
        row = self.check(first, second, through=DAY)["funds"]["QQQ"]
        self.assertEqual(row["publisher_support"], dict(issuer_only=0, vendor_only=1, both=0))
        self.assertEqual(len(row["complete_records"]), 2)
        self.assertEqual(row["issuer_unverified_sessions"], 1)
        issuer = self.ledger(first=START, events=[(START, "4"), (DAY, "2.00")])
        report = self.check(first, second, issuer)
        self.assertEqual(report, self.check(issuer, first, second))
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["status"], "COVERED")
        row = report["funds"]["QQQ"]
        self.assertEqual(row["publisher_support"], dict(issuer_only=1, vendor_only=0, both=1))
        self.assertEqual((row["event_sessions"], row["no_split_sessions"]), (1, 1))
        self.assertEqual(row["requests"], [])
        self.assertEqual(row["issuer_unverified_sessions"], 0)
        self.assertEqual(len(report["complete_records"]), 1)

    def test_flagged_only_and_missing_require_distinct_repairs(self):
        folder = self.feed(flagged=True)
        report = self.check(folder)
        row = report["funds"]["QQQ"]
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(row["event_sessions"] + row["no_split_sessions"], 0)
        self.assertEqual(row["unverified_sessions"], 2)
        flagged, missing = row["requests"]
        self.assertEqual((flagged["kind"], flagged["first"], flagged["sessions"]), ("flagged_only", str(DAY), 1))
        self.assertEqual(row["sources"][flagged["records"][0]]["flagged_responses"], ["QQQ-eod.json"])
        self.assertEqual((missing["kind"], missing["first"], missing["sessions"]), ("missing", str(END), 1))
        covered = self.check(folder, self.ledger(events=[(DAY, "2")]))
        self.assertEqual(covered["status"], "COVERED")
        self.assertEqual(len(covered["complete_records"]), 1)
        self.assertEqual(covered["funds"]["QQQ"]["publisher_support"]["issuer_only"], 2)

    def test_known_ratio_is_a_cross_check_only(self):
        start, ex = date(2017, 11, 29), date(2017, 11, 30)
        params = dict(symbols=["BIL"], start=start, through=ex)

        def review(folder):
            return self.check(folder, **params)["funds"]["BIL"]

        for value in (None, "2", "0.5"):
            with self.subTest(value=value):
                folder = self.ledger("BIL", ex, ex, events=[] if value is None else [(ex, value)])
                row = review(folder)
                known = row["known_checks"][str(ex)]
                self.assertEqual(known["new_per_old"], "0.5")
                if value == "0.5":
                    self.assertEqual(known["status"], "SUPPORTED")
                    self.assertEqual(row["event_sessions"], 1)
                else:
                    self.assertEqual(known["status"], "CONFLICT")
                    self.assertEqual(row["requests"][0]["kind"], "conflict")
                    self.assertEqual(row["complete_records"], [])
                    self.assertEqual(row["no_split_sessions"], 0)
        row = review(self.ledger())
        self.assertEqual(row["known_checks"][str(ex)]["status"], "UNVERIFIED")
        self.assertEqual(row["requests"][0]["kind"], "missing")

    def test_later_event_conflict_affects_capture_only(self):
        issuer, other = self.ledger(), self.ledger(first=END, events=[(END, "2")])
        report = self.check(issuer, other, through=DAY, split_through=END)
        self.assertEqual(report["status"], "BLOCKED")
        row = report["funds"]["QQQ"]
        self.assertEqual(len(row["study_complete_records"]), 1)
        self.assertEqual(row["complete_records"], [])
        self.assertEqual(row["unverified_sessions"], 1)
        self.assertEqual(row["requests"][0]["scope"], "capture_extension")
        self.assertEqual(row["requests"][0]["records"], sorted(row["sources"]))
        self.assertEqual(row["conflicts"][0]["date"], str(END))
        self.assertEqual(self.check(issuer, other, through=DAY)["status"], "COVERED")
        missing = self.check(self.ledger(first=START, last=START), through=DAY, split_through=END)
        self.assertEqual([r["scope"] for r in missing["funds"]["QQQ"]["requests"]],
                         ["study", "capture_extension"])

    def test_partial_sources_cannot_be_combined_across_days_or_funds(self):
        report = self.check(self.ledger(last=DAY), self.ledger(first=END))
        self.assertEqual(report["status"], "BLOCKED")
        row = report["funds"]["QQQ"]
        self.assertEqual(row["unverified_sessions"], 0)
        self.assertEqual(row["requests"][0]["kind"], "single_record")
        report = self.check(self.ledger(), self.ledger("BIL"), symbols=["BIL", "QQQ"])
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["requests"][0]["kind"], "panel_record")
        self.assertTrue(all(f["complete_records"] for f in report["funds"].values()))

    def test_pinned_horizon_and_provider_input_reuse(self):
        home = self.base / "home"
        prices = marilux(self.base / "primary", ["QQQ"])
        key, _ = capture(home, "Marilux", [prices], END)
        options = dict(home=home, snapshot=key, through=DAY)
        issuer = self.ledger(last=DAY)
        result = self.check(issuer, **options)
        self.assertEqual(result["split_through"], END)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["funds"]["QQQ"]["requests"][0]["scope"], "capture_extension")
        with self.assertRaisesRegex(ValueError, "verified capture cutoff"):
            self.check(issuer, **options, split_through=DAY)
        with self.assertRaisesRegex(ValueError, "must match the capture"):
            self.check(issuer, **options, symbols=["BIL"])
        with self.assertRaisesRegex(ValueError, "must match the capture"):
            self.check(issuer, **options, provider="EODHD")
        with self.assertRaisesRegex(ValueError, "reuses a price provider"):
            self.check(self.ledger(raw=(prices / "raw.zip").read_bytes()), **options)
        for archive in ("raw.zip", "adj.zip"):
            with self.subTest(archive=archive), ZipFile(prices / archive) as z:
                copied = self.ledger(raw=z.read(z.namelist()[0]))
                with self.assertRaisesRegex(ValueError, "ZIP member"):
                    self.check(issuer, copied, **options)

    def test_invalid_receipts_fail_before_reporting_coverage(self):
        folder = self.feed()
        with self.assertRaisesRegex(ValueError, "own price feed"):
            self.check(folder, provider="EODHD")
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.check(folder, folder)
        (folder / "QQQ-splits.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.check(folder)
        with self.assertRaisesRegex(ValueError, "completed XNYS"):
            self.check(self.ledger(), split_through=date(2024, 1, 6))

    def test_command_distinguishes_covered_blocked_and_invalid(self):
        issuer = self.ledger()
        for code, folder in ((0, issuer), (2, self.feed()), (1, self.base / "absent")):
            argv = ["split_review", "--start", str(START), "--through", str(END),
                    "--symbols", "QQQ", "--events", str(folder)]
            out, err = StringIO(), StringIO()
            with patch("sys.argv", argv), redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as e:
                main()
            self.assertEqual(e.exception.code, code)
            if code == 1:
                self.assertEqual(out.getvalue(), "")
                self.assertIn("Split review failed", err.getvalue())
            else:
                result = json.loads(out.getvalue())
                self.assertFalse(result["research_authorized"])
                self.assertEqual(result["status"], "BLOCKED" if code else "COVERED")
