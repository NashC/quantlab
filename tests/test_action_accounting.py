"""Invented share movements and hashed provider and issuer records."""

import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.action_accounting import _dates, _fund, _ledger, _timing, audit, main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_events import _Ledger
from test_history import issuer
from test_history_workbooks import workbook

DAYS = ("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08")
FIRST, EX, LAST, PAY, NEXT = DAYS


def bars(*prices):
    return [dict(date=d, open=str(p), high=str(p), low=str(p), close=str(p), volume="5", adjusted_close="100")
            for d, p in zip(DAYS, prices)]


class LedgerTests(unittest.TestCase):
    def test_earlier_receivable_survives_split_new_entitlement_excludes_reinvestment(self):
        # One share earns $10. At the split, two new shares earn $1 each before
        # the first $10 is invested. Only the latter $2 remains outstanding.
        result = _ledger(bars(100, 90, 44), {EX: "10", LAST: "1"}, {LAST: "2"}, {EX: LAST, LAST: PAY})
        self.assertFalse(result["daily_gaps_over_one_bp"])
        row = result["events"][LAST]
        self.assertEqual((row["entitlement_usd"], row["reinvested_usd"], row["receivable_usd"]), ("2", "10", "2"))
        self.assertEqual(result["pay_date"]["pending_usd"], {PAY: "2"})
        self.assertEqual(Decimal(result["pay_date"]["relative_to_ex_date_bp"]), 0)

    def test_reverse_split_and_weekend_payment_roll_to_next_close(self):
        result = _ledger(bars(100, 198, 198, 198, 200), {EX: "2"}, {EX: "0.5"}, {EX: "2024-01-06"})
        self.assertEqual(result["events"][EX]["entitlement_usd"], "1")
        self.assertEqual(result["events"][NEXT]["reinvested_usd"], "1")
        self.assertEqual(result["pay_date"]["shares"], "0.505")
        self.assertEqual(Decimal(result["pay_date"]["relative_to_ex_date_bp"]), -1)

    def test_multiple_entitlements_same_pay_day_and_same_day_reinvestment(self):
        result = _ledger(bars(100, 99, 98), {EX: "1", LAST: "1"}, {}, {EX: LAST, LAST: LAST})
        self.assertEqual(result["events"][LAST]["reinvested_usd"], "2")
        self.assertEqual(result["pay_date"]["pending_usd"], {})

    def test_adjusted_price_cannot_change_share_ledger_and_one_bp_is_inclusive(self):
        prices = bars(100, 99)
        prices[1]["adjusted_close"] = "100.01"
        first = _ledger(prices, {EX: "1"}, {}, {EX: EX})
        self.assertFalse(first["daily_gaps_over_one_bp"])
        self.assertFalse(first["drift_over_one_bp"])
        prices[1]["adjusted_close"] += "00001"
        second = _ledger(prices, {EX: "1"}, {}, {EX: EX})
        self.assertEqual(first["pay_date"], second["pay_date"])
        self.assertIn(EX, second["daily_gaps_over_one_bp"])
        self.assertTrue(second["drift_over_one_bp"])

    def test_crossing_and_reversing_cumulative_drift_stays_visible(self):
        prices = bars(100, 100, 100, 100, 100)
        for row, adj in zip(prices, ("100", "100.008", "100.016", "100.008", "100")):
            row["adjusted_close"] = adj
        result = _ledger(prices, {}, {}, {})
        self.assertFalse(result["daily_gaps_over_one_bp"])
        self.assertTrue(result["drift_over_one_bp"])
        self.assertEqual(result["peak_adjusted_date"], LAST)
        self.assertEqual(Decimal(result["adjusted_vs_ex_date_bp"]), 0)

    def test_only_unreported_split_silence_can_be_conditional(self):
        panel = dict(bars=bars(100, 100), actions="EODHD reported", dividends=[], splits=[])
        ledgers = {"dividends": _Ledger(FIRST, EX, "cash", {})}

        def check():
            return _fund("BIL", panel, ledgers, list(DAYS[:2]), {}, {})

        self.assertEqual(check()["action_basis"], "CONDITIONAL")
        panel["splits"] = [dict(date=EX, ratio="2")]
        self.assertIsNone(check()["ledger"])
        ledgers["splits"] = _Ledger(FIRST, EX, "split", {EX: "3"})
        self.assertIn("split_disagreement", check()["first_blockers"])
        ledgers["splits"] = _Ledger(FIRST, EX, "split", {EX: "2"})
        self.assertEqual(check()["action_basis"], "ISSUER_COVERED")
        ledgers["dividends"] = _Ledger(FIRST, FIRST, "short", {})
        self.assertIn("cash_coverage", check()["first_blockers"])
        panel["bars"].pop()
        with self.assertRaisesRegex(ValueError, "complete XNYS"):
            check()

    def test_known_split_without_terms_and_provider_only_cash_block_both_paths(self):
        sessions = ["2017-11-29", "2017-11-30"]
        panel = dict(bars=[dict(row, date=d) for d, row in zip(sessions, bars(100, 100))],
                     actions="EODHD reported", dividends=[dict(date=sessions[-1], amount="1")], splits=[])
        ledger = _Ledger(*sessions, "cash", {})
        result = _fund("BIL", panel, {"dividends": ledger}, sessions, {}, {})
        self.assertEqual(result["action_basis"], "BLOCKED")
        self.assertEqual(result["first_blockers"], dict(provider_only_cash=sessions[-1],
                                                         unsupported_split=sessions[-1]))
        self.assertIsNone(result["ledger"])

    def test_state_street_payment_date_column_and_broken_timing(self):
        with tempfile.TemporaryDirectory() as temp:
            path = issuer(Path(temp) / "source") / "distributions.xlsx"
            with ZipFile(path) as source:
                strings = source.read("xl/sharedStrings.xml").replace(b"</sst>", b"<si><t>01/05/2024</t></si></sst>")
                data = source.read("xl/worksheets/sheet1.xml").replace(
                    b'<c r="G2">', b'<c t="s" r="F2"><v>12</v></c><c r="G2">')
            with ZipFile(path, "w") as target:
                target.writestr("xl/sharedStrings.xml", strings)
                target.writestr("xl/worksheets/sheet1.xml", data)
            meta = dict(file=path.name, rows=[dict(date=EX)])
            evidence = dict(funds={"BIL": dict(dividends=meta)})
            files = {path.name: path.read_bytes(), "evidence.json": json_bytes(evidence)}
            self.assertEqual(_dates(files, "BIL", {}), {EX: PAY})
        for raw, reason in ((FIRST, "payment_before_ex_date"), (LAST, "payment_date_conflict"),
                            (None, "missing_payment_date")):
            paired, problems = _timing({EX: "1"}, {EX: raw}, {EX: PAY})
            self.assertFalse(paired)
            self.assertEqual(problems[EX]["reason"], reason)


    def test_invalid_provider_date_cannot_be_reinvested(self):
        for raw in ("2024-02-30", "20240105", "2024-01-05T12:00:00"):
            matched, issues = _timing({EX: "1"}, {EX: PAY}, {EX: raw})
            self.assertFalse(matched)
            self.assertEqual(issues[EX]["reason"], "invalid_payment_date")
            self.assertEqual(issues[EX]["provider"], raw)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = self.home / "provider"
        source.mkdir()
        receipt = dict(source="EODHD", status="collected", files={})
        dividends = [dict(date=EX, currency="USD", unadjustedValue="0.1", paymentDate=PAY)]
        for kind, rows in dict(eod=bars(100, "99.9", 100), div=dividends, splits=[]).items():
            name = f"IEF-{kind}.json"
            raw = json_bytes(rows)
            (source / name).write_bytes(raw)
            receipt["files"][name] = dict(sha256=digest(raw), rows=len(rows), first=FIRST,
                                          through=LAST, received="2024-01-04T22:10:00Z")
        (source / "receipt.json").write_bytes(json_bytes(receipt))
        self.start, self.end = map(date.fromisoformat, (FIRST, LAST))
        self.key, _ = capture(self.home, "EODHD", [source], self.end)
        self.folder = self.home / "issuer"
        self.folder.mkdir()
        self.book = self.folder / "IEF.xls"
        self.book.write_text(workbook().replace("MSCI Emerging Markets", "7-10 Year Treasury Bond"))
        self.update()

    def update(self):
        cash = dict(first=FIRST, through=LAST, received="2024-01-04T23:10:00Z",
                    file=self.book.name, sha256=digest(self.book.read_bytes()),
                    basis="ex_date_usd_per_new_share", url="https://www.ishares.com/IEF.xls",
                    rows=[dict(date=EX, amount="0.1")])
        (self.folder / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds={"IEF": dict(dividends=cash)})))

    def check(self):
        return audit(self.home, self.key, self.folder, start=self.start, through=self.end)["funds"]["IEF"]

    def test_replay_hashes_payable_date_outside_window_is_unpaid(self):
        item = self.check()
        self.assertEqual(item["action_basis"], "CONDITIONAL")
        self.assertEqual(item["matched_dates"], {EX: PAY})
        self.assertEqual(item["ledger"]["pay_date"]["pending_usd"], {PAY: "0.1"})
        self.book.write_text(self.book.read_text().replace("Jan 05", "Jan 08"))
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()
        self.update()
        item = self.check()
        self.assertIsNone(item["ledger"]["pay_date"])
        self.assertEqual(item["payment_issues"][EX]["issuer"], NEXT)
        self.assertIn(EX, item["ledger"]["events"])

    def test_accounting_subset_cannot_invent_or_repeat_a_fund(self):
        for symbols in (["IEF", "IEF"], ["BIL"], []):
            with self.subTest(symbols=symbols), self.assertRaises(ValueError):
                audit(self.home, self.key, self.folder, start=self.start, through=self.end, symbols=symbols)

    def test_cli_is_review_only_and_never_authorizes(self):
        argv = ["accounting", "--snapshot", self.key, "--home", str(self.home), "--issuer", str(self.folder),
                "--start", FIRST, "--through", LAST, "--symbols", "IEF"]
        with patch("sys.argv", argv), patch("builtins.print") as output, self.assertRaises(SystemExit) as exit_:
            main()
        self.assertEqual(exit_.exception.code, 2)
        result = json.loads(output.call_args.args[0])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["status"], "REVIEW")
        self.assertFalse((self.home / "runs").exists())
