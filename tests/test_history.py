"""Offline import and replay of invented prices and corporate actions."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.codec import digest, json_bytes
from quantlab.history import capture, verify
from quantlab.history_compare import diagnose_snapshot
from quantlab.history_coverage import ARCHIVE_STARTS, INDUSTRY_STARTS, SECTOR_STARTS, STARTS, coverage, panel_symbols
from quantlab.history_events import _read_evidence
from quantlab.history_qualification import qualify
from quantlab.history_sources import state_street_cash
from quantlab.ingest import EXPORT_SETTINGS

END = date(2024, 1, 3)
DAYS = ("2024-01-02", "2024-01-03")


def marilux(folder, symbols):
    folder.mkdir()
    settings = "\n".join(f'{key} = "{value}"' for key, value in EXPORT_SETTINGS.items())
    (folder / "bundle.toml").write_text(
        'raw_file = "raw.zip"\nadjusted_file = "adj.zip"\nsource_url = "https://marilux.dev/en/data"\n'
        'terms_reference = "invented"\n[settings]\n' + settings)
    for name in ("raw", "adj"):
        with ZipFile(folder / f"{name}.zip", "w") as archive:
            for symbol in symbols:
                price = 100 + list(STARTS).index(symbol)
                archive.writestr(f"{symbol}_daily.csv", "date,open,high,low,close,volume\n" + "".join(
                    f"{day},{price},{price},{price},{price},10\n" for day in DAYS))
    return folder


def issuer(folder, symbol="BIL"):
    folder.mkdir()
    headers = ["FUND NAME", "TICKER", "CUSIP", "EX-DATE", "RECORD DATE", "PAYABLE DATE",
               "DIVIDEND ($)", "SHORT TERM CAPITAL GAIN ($)", "LONG TERM CAPITAL GAIN ($)", "FREQUENCY"]
    strings = headers + [symbol, "01/03/2024"]
    with ZipFile(folder / "distributions.xlsx", "w") as archive:
        archive.writestr("xl/sharedStrings.xml", "<sst>" + "".join(
            f"<si><t>{value}</t></si>" for value in strings) + "</sst>")
        header = "".join(f'<c t="s" r="{col}1"><v>{i}</v></c>' for i, col in enumerate("ABCDEFGHIJ"))
        archive.writestr("xl/worksheets/sheet1.xml", f'<sheet><sheetData><row>{header}</row><row>'
                         '<c t="s" r="B2"><v>10</v></c><c t="s" r="D2"><v>11</v></c>'
                         '<c r="G2"><v>0.5</v></c><c r="I2"><v>0.25</v></c></row></sheetData></sheet>')
    (folder / "split.pdf").write_bytes(b"invented")
    (folder / "receipts.json").write_bytes(json_bytes(dict(source_sha256={
        p.name: digest(p.read_bytes()) for p in folder.iterdir()})))
    return folder


def eodhd(folder, actions=True, *, symbol="QQQ"):
    bars = [dict(date=day, open=p, high=p, low=p, close=p, volume=5, adjusted_close=99)
            for day, p in zip(DAYS, (200, 99))]
    responses = {"eod": bars[::-1]}
    if actions:
        responses.update(div=[dict(date=DAYS[1], currency="USD", unadjustedValue=1, value=8)],
                         splits=[dict(date=DAYS[1], split="2/1")])
    receipt = dict(source="EODHD", status="collected", files={})
    for kind, rows in responses.items():
        data = json_bytes(rows)
        name = f"{symbol}-{kind}.json"
        (folder / name).write_bytes(data)
        receipt["files"][name] = dict(sha256=digest(data), rows=len(rows), first=DAYS[0],
                                       through=DAYS[1], received="2024-01-03T22:10:00Z")
    (folder / "receipt.json").write_bytes(json_bytes(receipt))
    return folder


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.root = self.home / "history"

    def test_ten_funds_multiple_groups_and_no_zero_cash_assumption(self):
        groups = [marilux(self.base / str(i), list(STARTS)[i:i+5]) for i in (0, 5)]
        key, m = capture(self.home, "Marilux", groups, END)
        self.assertEqual(m["status"], "REVIEW")
        self.assertEqual(m["common_sessions"], 2)
        self.assertEqual(m["panel"]["common_returns"], 1)
        self.assertIn("A common retrieval day is unconfirmed across groups", m["issues"])
        self.assertEqual(len(m["funds"]), 10)
        for fund in m["funds"].values():
            self.assertEqual(fund["coverage"]["observed_sessions"], 2)
            self.assertEqual(fund["validation"]["status"], "UNVERIFIED")
        (groups[0] / "raw.zip").unlink()
        self.assertEqual(verify(self.home, key), m)
        self.assertFalse((self.home / "runs").exists())

    def test_issuer_aggregates_capital_gain_and_requires_original_hashes(self):
        source = marilux(self.base / "source", ["BIL"])
        evidence = issuer(self.base / "evidence")
        key, m = capture(self.home, "Marilux", [source], END, evidence)
        result = m["funds"]["BIL"]["validation"]
        self.assertEqual((result["dividends"], result["status"]), (1, "REVIEW"))
        data = json.loads((self.root / "objects" / m["normalized_sha256"]).read_bytes())
        self.assertEqual(data["BIL"]["dividends"][0]["amount"], "0.75")
        (evidence / "split.pdf").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Issuer"):
            capture(self.home, "Marilux", [source], END, evidence)
        self.assertEqual(verify(self.home, key), m)

    def test_archive_issuer_check_leaves_study_selection_unchanged(self):
        data = (issuer(self.base / "issuer", "XLRE") / "distributions.xlsx").read_bytes()
        self.assertEqual(state_street_cash(data), {"SPY": {}, "BIL": {}})
        parts = {}
        cash = state_street_cash(data, symbols=SECTOR_STARTS, components=parts)
        self.assertEqual(parts["XLRE"]["2024-01-03"], dict(dividend=0.5, short_term=0, long_term=0.25))
        self.assertEqual(set(cash), set(SECTOR_STARTS))
        self.assertEqual(str(cash["XLRE"]["2024-01-03"]), "0.75")
        self.assertFalse(cash["XLB"])

    def test_eodhd_split_dividend_and_revisions_do_not_change_prior_snapshot(self):
        folder = eodhd(self.base)
        key, m = capture(self.home, "EODHD", [folder], END)
        self.assertEqual(m["funds"]["QQQ"]["validation"]["status"], "PASS")
        self.assertEqual(m["funds"]["SPY"]["coverage"]["gaps"][0]["kind"], "entire")
        self.assertEqual(m["common_sessions"], 0)
        eodhd(folder, actions=False)
        new, changed = capture(self.home, "EODHD", [folder], END)
        self.assertNotEqual(key, new)
        self.assertNotEqual(m["normalized_sha256"], changed["normalized_sha256"])
        self.assertEqual(changed["funds"]["QQQ"]["validation"]["status"], "UNVERIFIED")
        self.assertEqual(verify(self.home, key), m)
        self.assertEqual(verify(self.home, new), changed)

    def test_archive_targets_are_sessions_and_leave_study_unchanged(self):
        self.assertEqual(len(ARCHIVE_STARTS), 38)
        self.assertEqual(panel_symbols(None), tuple(STARTS))
        for symbol in ("KBE", "KIE", "KCE"):
            self.assertEqual(INDUSTRY_STARTS[symbol], date(2005, 11, 15))
        for symbol in ("KRE", "XPH", "XME", "XOP", "XRT"):
            self.assertEqual(INDUSTRY_STARTS[symbol], date(2006, 6, 22))
        for starts, expected in ((SECTOR_STARTS, 68268), (INDUSTRY_STARTS, 80844)):
            total = 0
            for symbol, start in starts.items():
                span = coverage(symbol, [], through=date(2026, 12, 11))
                self.assertEqual(span["expected_first"], str(start))
                total += span["expected_sessions"]
                with self.assertRaises(ValueError):
                    panel_symbols([symbol])
            self.assertEqual(total, expected)

    def test_sector_and_industry_replay_diagnostics_and_qualification_boundary(self):
        for symbol in ("XLRE", "XBI"):
            folder = eodhd(self.base, symbol=symbol)
            key, m = capture(self.home, "EODHD", [folder], END)
            self.assertEqual(m["schema"], 3)
            self.assertFalse(m["research_authorized"])
            self.assertEqual(set(m["funds"]), {symbol})
            self.assertEqual(m["panel"]["expected_first"], str(ARCHIVE_STARTS[symbol]))
            self.assertEqual(m["panel"]["common_returns"], 1)
            self.assertEqual(m["status"], "REVIEW")
            self.assertEqual(m["funds"][symbol]["validation"]["status"], "PASS")
            self.assertEqual(verify(self.home, key, current=True), m)
            result = diagnose_snapshot(self.home, key, symbols=[symbol], start=date(2024, 1, 2), through=END)
            self.assertEqual(set(result["funds"]), {symbol})
            with self.assertRaisesRegex(ValueError, "diagnostics only"):
                qualify(self.home, key)
            with self.assertRaisesRegex(ValueError, "study evidence"):
                _read_evidence(folder, {"provider": "Marilux"})

    def test_archive_rejects_mixed_receipts_and_partial_ticker_matches(self):
        for symbol in ("XLRE", "XLREX", "XLR", "XLB/../XLB"):
            folder = eodhd(self.base)
            receipt = json.loads((folder / "receipt.json").read_bytes())
            receipt["files"][f"{symbol}-eod.json"] = receipt["files"]["QQQ-eod.json"]
            (folder / "receipt.json").write_bytes(json_bytes(receipt))
            with self.assertRaisesRegex(ValueError, "separate|Unexpected response"):
                capture(self.home, "EODHD", [folder], END)
        self.assertFalse(self.root.exists())

    def test_verify_detects_tampering_and_refuses_path_traversal(self):
        key, m = capture(self.home, "EODHD", [eodhd(self.base)], END)
        with self.assertRaises(ValueError):
            verify(self.home, "../" + key)
        for sha in (m["normalized_sha256"], m["sources"][0]["files"]["QQQ-splits.json"]):
            path = self.root / "objects" / sha
            original = path.read_bytes()
            path.write_bytes(b"damage")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify(self.home, key)
            path.write_bytes(original)
        (self.root / "snapshots" / key).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify(self.home, key)

    def test_refuse_missing_dates_swapped_files_duplicate_groups_and_links(self):
        folder = marilux(self.base / "source", ["SPY"])
        with self.assertRaisesRegex(ValueError, "distinct"):
            capture(self.home, "Marilux", [folder, folder], END)
        with self.assertRaisesRegex(ValueError, "cutoff"):
            capture(self.home, "Marilux", [folder], date(2024, 1, 2))
        with ZipFile(folder / "adj.zip", "w") as archive:
            archive.writestr("BIL_day.csv", "date,open,high,low,close,volume\n2024-01-03,10,10,10,10,1\n")
        with self.assertRaisesRegex(ValueError, "sessions differ"):
            capture(self.home, "Marilux", [folder], END)
        folder = eodhd(self.base)
        (folder / "QQQ-div.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "digest"):
            capture(self.home, "EODHD", [folder], END)
        (folder / "QQQ-div.json").unlink()
        (folder / "QQQ-div.json").symlink_to(folder / "QQQ-eod.json")
        with self.assertRaisesRegex(ValueError, "regular"):
            capture(self.home, "EODHD", [folder], END)
        self.assertFalse(self.root.exists())

    def test_interrupted_publication_deduplicates_objects_and_rejects_links(self):
        src = eodhd(self.base)
        with patch("quantlab.history.record", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                capture(self.home, "EODHD", [src], END)
        self.assertFalse(list((self.root / "snapshots").iterdir()))
        objects = set((self.root / "objects").iterdir())
        key, m = capture(self.home, "EODHD", [src], END)
        self.assertEqual(objects, set((self.root / "objects").iterdir()))
        self.assertEqual(verify(self.home, key), m)
        path = self.root / "objects" / m["sources"][0]["files"]["QQQ-div.json"]
        path.unlink()
        path.symlink_to(src / "QQQ-div.json")
        with self.assertRaisesRegex(ValueError, "link"):
            verify(self.home, key)

    def test_eodhd_action_window_and_receipt_flags_cannot_be_silently_passed(self):
        folder = eodhd(self.base)
        receipt = folder / "receipt.json"
        data = json.loads(receipt.read_bytes())
        data["files"]["QQQ-div.json"]["first"] = DAYS[1]
        data["status"] = "review"
        receipt.write_bytes(json_bytes(data))
        key, m = capture(self.home, "EODHD", [folder], END)
        self.assertTrue(m["issues"])
        self.assertEqual(m["funds"]["QQQ"]["validation"]["status"], "UNVERIFIED")
        self.assertEqual(verify(self.home, key), m)
        data["files"]["QQQ-eod.json"]["received"] = "2024-01-03T20:59:59Z"
        receipt.write_bytes(json_bytes(data))
        with self.assertRaisesRegex(ValueError, "predates"):
            capture(self.home, "EODHD", [folder], END)

    def test_repeated_price_history_even_if_numeric_format_changes(self):
        folder = marilux(self.base / "pair", ["SPY", "QQQ"])
        with ZipFile(folder / "raw.zip", "w") as z:
            for symbol, price in (("SPY", "100"), ("QQQ", "100.00")):
                z.writestr(f"{symbol}_day.csv", "date,open,high,low,close,volume\n" + "".join(
                    f"{day},{price},{price},{price},{price},10\n" for day in DAYS))
        with self.assertRaisesRegex(ValueError, "Repeated"):
            capture(self.home, "Marilux", [folder], END)

    def test_old_snapshot_gets_read_only_current_assessment(self):
        src = marilux(self.base / "pair", ["BIL"])
        _, m = capture(self.home, "Marilux", [src], END, issuer(self.base / "issuer"))
        self.assertEqual(m["schema"], 2)
        self.assertEqual(m["sources"][0]["retrieval_basis"], "import_upper_bound")
        self.assertEqual(m["funds"]["BIL"]["cash_diagnostics"], {DAYS[1]: "consistent_with_price_only"})
        self.assertEqual(m["funds"]["BIL"]["validation"]["status"], "REVIEW")
        # Recreate the earlier on-disk layout independently of the v1 replay branch.
        old = json.loads(json_bytes(m))
        old["schema"] = 1
        del old["panel"], old["sources"][0]["retrieval_basis"]
        del old["funds"]["BIL"]["cash_diagnostics"], old["funds"]["BIL"]["evidence"]
        key = digest(json_bytes(old))
        (self.root / "snapshots" / key).write_bytes(json_bytes(old))
        def inventory():
            return {p: digest(p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}
        before = inventory()
        self.assertEqual(verify(self.home, key), old)
        self.assertEqual(verify(self.home, key, current=True), m)
        self.assertEqual(before, inventory())

    def test_backward_adjustment_diagnostic_keeps_return_flag(self):
        folder = eodhd(self.base)
        data = json.loads((folder / "receipt.json").read_bytes())
        # Price rises from 100 to 101 plus cash of 1. Prior-close discount gives 101/99.
        for name, values in (
            ("QQQ-splits.json", []),
            ("QQQ-eod.json", [dict(date=d, open=p, low=p, high=p, close=p, volume=5, adjusted_close=a)
                              for d, p, a in zip(DAYS, (100, 101), (99, 101))]),
        ):
            (folder / name).write_bytes(json_bytes(values))
            data["files"][name].update(rows=len(values), sha256=digest(json_bytes(values)))
        (folder / "receipt.json").write_bytes(json_bytes(data))
        _, m = capture(self.home, "EODHD", [folder], END)
        q = m["funds"]["QQQ"]
        self.assertEqual(q["cash_diagnostics"], {DAYS[1]: "consistent_with_backward_adjustment"})
        self.assertEqual(q["validation"]["status"], "REVIEW")
        self.assertEqual([x["reason"] for x in q["validation"]["flags"]], ["return_gap"])

    def test_review_cannot_pass_through_clean_receipt_header(self):
        folder = eodhd(self.base, actions=False)
        data = json.loads((folder / "receipt.json").read_bytes())
        data["files"] = {}
        # All BIL sessions through this cutoff. No economic movement or action.
        for kind in ("eod", "div", "splits"):
            name = f"BIL-{kind}.json"
            rows = [] if kind != "eod" else [
                dict(date=d, open=1, high=1, low=1, close=1, adjusted_close=1, volume=42)
                for d in ("2007-05-30", "2007-05-31")]
            (folder / name).write_bytes(json_bytes(rows))
            data["files"][name] = dict(rows=len(rows), sha256=digest(json_bytes(rows)), first="2007-05-30",
                                       through="2007-05-31", received="2007-05-31T22:00:00Z")
        for review in (False, True):
            data["files"]["BIL-eod.json"]["revision"] = {"review": review}
            (folder / "receipt.json").write_bytes(json_bytes(data))
            _, m = capture(self.home, "EODHD", [folder], date(2007, 5, 31))
            self.assertEqual(m["funds"]["BIL"]["status"], "REVIEW" if review else "PASS")
            self.assertEqual(m["funds_passing"], 0 if review else 1)

    def test_issuer_cadence_exposes_stale_workbook(self):
        folder = marilux(self.base / "pair", ["BIL"])
        for name in ("raw.zip", "adj.zip"):
            with ZipFile(folder / name, "w") as archive:
                archive.writestr("BIL_day.csv", "date,open,high,low,close,volume\n" + "".join(
                    f"{day},100,100,100,100,2\n" for day in (*DAYS, "2024-04-01")))
        _, m = capture(self.home, "Marilux", [folder], date(2024, 4, 1), issuer(self.base / "issuer"))
        self.assertEqual(m["funds"]["BIL"]["evidence"]["gaps"], [
            {"start": DAYS[1], "end": "2024-04-01", "days": 89}])

    def test_reject_swapped_adjustments_and_bad_adjusted_ohlc(self):
        source = marilux(self.base / "source", ["SPY"])
        for name, error in (("SPY_day_raw_2024.csv", "label"), ("SPY_day_adj_2024.csv", "OHLC")):
            with ZipFile(source / "adj.zip", "w") as z:
                z.writestr(name, "date,open,high,low,close,volume\n2024-01-02,100,70,80,100,10\n")
            with self.assertRaisesRegex(ValueError, error):
                capture(self.home, "Marilux", [source], END)
        self.assertFalse(self.root.exists())

    def test_refuse_future_action_wrong_symbol_or_invalid_receipt_time(self):
        folder = eodhd(self.base)
        path = folder / "receipt.json"
        source = json.loads(path.read_bytes())
        for change, error in (("future", "beyond"), ("ticker", "symbol"), ("clock", "response time")):
            data = json.loads(json_bytes(source))
            name = "QQQ-div.json"
            meta = data["files"][name]
            row = dict(date=DAYS[1], symbol="QQQ.US", unadjustedValue=1, currency="USD")
            if change == "future":
                row["date"] = meta["through"] = "2024-01-04"
                meta["received"] = "2024-01-04T22:00:00Z"
            elif change == "ticker":
                row["symbol"] = "SPY.US"
            else:
                data["completed"] = "2024-01-03T22:09:59Z"
            (folder / name).write_bytes(json_bytes([row]))
            meta["sha256"] = digest(json_bytes([row]))
            path.write_bytes(json_bytes(data))
            with self.assertRaisesRegex(ValueError, error):
                capture(self.home, "EODHD", [folder], END)
        self.assertFalse(self.root.exists())
