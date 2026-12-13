"""Synthetic pilot captures and calendar conflicts."""

import json
import unittest
from datetime import date
from unittest.mock import patch

import test_historical_pilot as fixtures
from quantlab.codec import json_bytes
from quantlab.history_events import _Ledger
from quantlab.pilot_actions import _context, _notes, _payments, _splits, audit, main

FIRST = "2024-01-02"
EX = "2024-01-03"
PAY = "2024-01-04"


class ActionTests(unittest.TestCase):
    def test_dates_repeated_across_rows_are_context_only(self):
        row = ("BIL", FIRST, FIRST, "Monthly")
        rows = {FIRST: [row], EX: [row, ("XYZ", *row[1:]), ("ABC", FIRST, PAY, "Monthly")]}
        context = _context(rows, "BIL", EX, FIRST)
        self.assertTrue(context["record_before_ex"])
        self.assertEqual(context["matching_funds_including_self"], 2)
        self.assertEqual(context["repeated_from_previous_ex"], FIRST)
        with self.assertRaises(ValueError):
            _context(rows, "BIL", EX, PAY)

    def test_secondary_match_does_not_silently_settle_payment(self):
        ledger = _Ledger(EX, PAY, "id", {FIRST: "2", EX: "0.99"})
        provider = [dict(date=EX, paymentDate=PAY, recordDate=EX, unadjustedValue="0.99")]
        files = {"evidence.json": json_bytes(dict(funds={"BIL": dict(dividends=dict(
            first=FIRST, through=PAY, file="fixture.csv"))}))}

        def compare(cash, day=EX):
            notes = {day: dict(paid=PAY, cash=cash)}
            with patch("quantlab.pilot_actions._dates", return_value={EX: FIRST}):
                result = _payments("BIL", EX, PAY, ledger, provider, files, notes, {})
            self.assertTrue(result["issuer_window_complete"])
            self.assertEqual(result["matched"], 0)
            self.assertEqual(list(result["issues"]), [EX])
            issue = result["issues"][EX]
            self.assertEqual(issue["reason"], "payment_before_ex_date")
            self.assertEqual(issue["issuer"], FIRST)
            return issue["secondary"]["supports"]

        self.assertEqual(compare("0.990"), ["provider"])
        self.assertEqual(compare("1.98"), [])
        with self.assertRaisesRegex(ValueError, "current payment"):
            compare("0.99", FIRST)

    def test_matched_payment_can_have_different_original_cash(self):
        ledger = _Ledger(EX, PAY, "id", {EX: "0.99"})
        files = {"evidence.json": json_bytes(dict(funds={"IEF": dict(dividends={})}))}
        row = dict(date=EX, paymentDate=PAY, value="0.99", unadjustedValue="0.98999")
        with patch("quantlab.pilot_actions._dates", return_value={EX: PAY}):
            def compare(*rows):
                return _payments("IEF", EX, PAY, ledger, rows, files, {}, {})
            result = compare(row)
            self.assertEqual(result["matched"], 1)
            self.assertEqual(result["amount_differences"], {EX: dict(issuer="0.99", provider="0.98999")})
            self.assertFalse(compare(dict(row, unadjustedValue="0.9900"))["amount_differences"])
            self.assertEqual(compare()["issuer_only"], [EX])
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                compare(row, row)

    def test_notes_reject_duplicates_bad_dates_and_foreign_funds(self):
        for raw in (b'{"BIL":{},"BIL":{}}', b'{"GLD":{}}', b'{}', b'x' * 65537,
                    *[json_bytes({"BIL": {EX: dict(paid=paid, cash=amount)}})
                      for paid, amount in ((FIRST, "1"), ("20240104", "1"), (PAY, "NaN"), (PAY, -1))]):
            with self.subTest(raw=raw[:64]), self.assertRaises(ValueError):
                _notes(raw)
        good = {"BIL": {EX: dict(paid=PAY, cash="0.01")}}
        self.assertEqual(_notes(json_bytes(good)), good)

    def test_no_self_verification_or_coverage_outside_notice(self):
        days = list(map(date.fromisoformat, [FIRST, EX, PAY]))
        provider = _Ledger(FIRST, PAY, "original", {EX: "2"})
        def check(issuer):
            return _splits("SPY", days, issuer, provider, "record", "receipt")

        self.assertEqual(check({})["unsupported_sessions"], 3)
        notice = {"splits": _Ledger(EX, EX, "announcement", {EX: "2"})}
        result = check(notice)
        self.assertEqual([v["sessions"] for v in result["issuer_unverified"]], [1, 1])
        self.assertEqual(result["issuer_no_split"], [])
        self.assertEqual(result["issuer_events"][0]["records"], ["record"])
        conflicts = check({"splits": _Ledger(FIRST, PAY, "empty", {})})["conflicts"]
        self.assertEqual(conflicts[0]["values"], {"record": None, "receipt": "2"})


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.pilot = fixtures.HistoricalPilotTests()
        self.addCleanup(self.pilot.doCleanups)
        self.pilot.setUp()
        self.key = self.pilot.snapshot()

    def replay(self):
        return audit(self.pilot.home, self.key, self.pilot.issuer, start=fixtures.START, through=fixtures.END)

    def test_issuer_absence_must_be_explicit_and_hashed(self):
        result = self.replay()
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["status"], "CHECKED")
        self.assertEqual(result["summary"]["split_sessions"], 3)
        self.assertEqual(result["funds"]["BIL"]["splits"]["issuer_no_split"][0]["sessions"], 1)
        (self.pilot.issuer / "BIL-splits.csv").write_text("edited")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.replay()

    def test_cli_preserves_a_missing_split_history(self):
        record = self.pilot.issuer / "evidence.json"
        info = json.loads(record.read_bytes())
        del info["funds"]["IEF"]["splits"]
        record.write_bytes(json_bytes(info))
        argv = ["actions", "--home", str(self.pilot.home), "--snapshot", self.key,
                "--issuer", str(self.pilot.issuer), "--start", str(fixtures.START), "--through", str(fixtures.END)]
        with patch("sys.argv", argv), patch("builtins.print") as out, self.assertRaises(SystemExit) as exc:
            main()
        self.assertEqual(exc.exception.code, 2)
        result = json.loads(out.call_args.args[0])
        self.assertEqual(result["summary"]["unsupported_split_sessions"], 1)
        self.assertEqual(result["status"], "REVIEW")
        self.assertFalse(result["research_authorized"])
