"""Synthetic study qualification and incident accounting."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.qualification_review import _diagnose, main, review
from test_history_qualification import DAYS, END, RETRIEVED, independent, paired


class QualificationReviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.issuer = independent(self.root / "issuer")
        self.key, _ = capture(self.home, "Marilux", [paired(self.root / "paired")], END)

    def check(self, *folders):
        return review(self.home, self.key, folders or (self.issuer,), start=date.fromisoformat(DAYS[0]), through=END)

    def adjust(self, folder, *, cash=None, ratio=None, omit=None):
        path = folder / "evidence.json"
        data = json.loads(path.read_bytes())
        spy = data["funds"]["SPY"]
        if cash:
            spy["dividends"]["rows"].append(dict(date=DAYS[1], amount=cash))
        if ratio:
            spy["splits"]["rows"].append(dict(date=DAYS[1], ratio=ratio))
        if omit:
            del spy[omit]
        path.write_bytes(json_bytes(data))
        return digest(path.read_bytes())

    def test_clean_replay_is_read_only_and_not_authorization(self):
        result = self.check()
        self.assertEqual(result["status"], "CHECKED")
        self.assertEqual(result["batch_sha256"], digest(json_bytes(result["batch"])))
        self.assertFalse(result["research_authorized"])
        self.assertEqual(set(result["funds"]), {"SPY", "IEF", "BIL"})
        for fund in result["funds"].values():
            self.assertEqual(fund["incidents"], [])
            self.assertEqual(fund["unverified_sessions"], {"splits": 0, "dividends": 0})
        (self.issuer / "SPY-splits.csv").write_text("changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()

    def test_multiple_reasons_one_day_and_exact_simultaneous_cash_and_split(self):
        other = independent(self.root / "other")
        key = self.adjust(other, cash="1.5", ratio="0.5")
        report = self.check(other, self.issuer)
        self.assertEqual(json_bytes(report), json_bytes(self.check(self.issuer, other)))
        self.assertEqual(report["status"], "BLOCKED")
        spy = report["funds"]["SPY"]
        self.assertEqual(spy["unverified_sessions"], {"dividends": 1, "splits": 1})
        self.assertEqual(spy["range_over_one_bp_dates"], [DAYS[1]])
        row, = spy["incidents"]
        self.assertEqual(row["date"], DAYS[1])
        self.assertTrue({"dividends_conflict", "splits_conflict", "economic_daily", "economic_peak_drift"}
                        <= {f["issue"] for f in row["findings"]})
        # 0.5 * (100 + 1.50) / 100 = 0.5075 gross under the alternative terms.
        diagnosis = row["diagnosis"]
        self.assertEqual(diagnosis["economic_range_bp"], "4925")
        self.assertEqual(diagnosis["conditional_no_split"], {})
        self.assertIsNone(diagnosis["cash_range_bp_if_no_split"])
        self.assertEqual(diagnosis["comparable_sources"], ["issuer"])
        self.assertEqual(spy["cross_source_dates"], [])
        self.assertEqual(diagnosis["scenarios"][key]["economic_bp"], "-4925")
        self.assertFalse(diagnosis["scenarios"][key]["economic_within_one_bp"])

    def test_exact_boundary_and_missing_split_do_not_clear_conflicts(self):
        other = independent(self.root / "other")
        third = independent(self.root / "third")
        key = self.adjust(other, cash="0.01")
        partial = self.adjust(third, cash="5", omit="splits")
        result = self.check(self.issuer, other, third)
        self.assertEqual(result["status"], "BLOCKED")
        incident, = result["funds"]["SPY"]["incidents"]
        diagnosis = incident["diagnosis"]
        self.assertEqual(diagnosis["scenarios"][partial], dict(unavailable=["splits"]))
        self.assertTrue(diagnosis["scenarios"][key]["economic_within_one_bp"])
        self.assertFalse(diagnosis["scenarios"][key]["backward_within_one_bp"])
        self.assertEqual(diagnosis["economic_range_bp"], "1")
        self.assertFalse(diagnosis["range_over_one_bp"])
        self.assertEqual(diagnosis["comparable_records"], 2)

    def test_conditional_cash_effect_never_supplies_missing_split_coverage(self):
        other = independent(self.root / "other")
        key = self.adjust(other, cash="1.000004", omit="splits")
        self.adjust(self.issuer, cash="1")
        result = self.check(self.issuer, other)
        spy = result["funds"]["SPY"]
        incident, = spy["incidents"]
        diagnosis = incident["diagnosis"]
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(spy["conditional_dates"], [DAYS[1]])
        self.assertEqual(diagnosis["scenarios"][key], {"unavailable": ["splits"]})
        self.assertEqual(diagnosis["conditional_no_split"][key]["economic_bp"], "100.0004")
        self.assertEqual(diagnosis["cash_range_bp_if_no_split"], "0.0004")
        self.assertEqual(diagnosis["comparable_records"], 1)
        self.assertIsNone(diagnosis["economic_range_bp"])
        # A reported split in any record invalidates the no-split sensitivity.
        self.adjust(self.issuer, ratio="2")
        new = self.check(self.issuer, other)["funds"]["SPY"]["incidents"][0]["diagnosis"]
        self.assertFalse(new["conditional_no_split"])
        self.assertIsNone(new["cash_range_bp_if_no_split"])

    def test_provider_and_issuer_findings_are_cross_referenced(self):
        folder = self.root / "eod"
        folder.mkdir()
        files = {}
        for suffix, data in [
            ("eod", [dict(date=d, open=99, close=99, low=99, high=99, volume=2, adjusted_close=98+i)
                     for i, d in enumerate(DAYS)]),
            ("div", [dict(date=DAYS[1], currency="USD", unadjustedValue=1)]),
            ("splits", []),
        ]:
            name = f"SPY-{suffix}.json"
            (folder / name).write_bytes(json_bytes(data))
            files[name] = dict(sha256=digest(json_bytes(data)), rows=len(data), received=RETRIEVED,
                               first=DAYS[0], through=DAYS[1])
        (folder / "receipt.json").write_bytes(json_bytes(dict(source="EODHD", status="collected", files=files)))
        result = self.check(self.issuer, folder)
        first, last = result["funds"]["SPY"]["incidents"]
        self.assertEqual(first["diagnosis"]["unavailable"], "outside_return_window")
        self.assertTrue({"dividends_conflict", "raw_close", "adjusted_daily", "adjusted_drift"}
                        <= {row["issue"] for row in last["findings"]})
        self.assertEqual(last["diagnosis"]["economic_range_bp"], "100")
        self.assertEqual(result["funds"]["SPY"]["cross_source_dates"], [DAYS[1]])
        self.assertIsNone(last["diagnosis"]["cash_range_bp_if_no_split"])
        self.assertEqual(result["status"], "BLOCKED")

    def test_no_bridging_or_scoring_after_window(self):
        days = [*DAYS, "2007-06-01"]
        previous = dict(zip(days[1:], days[:-1]))
        bars = {days[0]: {}, days[-1]: {}}
        for day, reason in ((days[-1], "missing_adjacent_close"), ("2007-06-04", "outside_return_window")):
            self.assertEqual(_diagnose("SPY", day, previous, bars, {}, {})["unavailable"], reason)

    def test_missing_price_and_receipt_tasks_survive_even_without_dated_conflicts(self):
        self.key, _ = capture(self.home, "Marilux",
                              [paired(self.root / "partial", symbols=["BIL", "SPY"], retrieved=None)], END)
        report = self.check()
        self.assertEqual(report["funds"]["IEF"]["missing_price_sessions"], 2)
        self.assertIn("verify_price_receipt", {t["action"] for t in report["batch"]["tasks"]})
        with patch("sys.argv", ["review", "--home", str(self.home), "--snapshot", self.key,
                                "--events", str(self.issuer), "--start", DAYS[0], "--through", DAYS[1]]), \
                patch("builtins.print") as output, self.assertRaises(SystemExit) as error:
            main()
        self.assertEqual(error.exception.code, 2)
        output.assert_called_once_with(json_bytes(report).decode(), end="")
