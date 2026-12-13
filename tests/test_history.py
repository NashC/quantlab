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
from quantlab.history_coverage import STARTS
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


def issuer(folder):
    folder.mkdir()
    headers = ["FUND NAME", "TICKER", "CUSIP", "EX-DATE", "RECORD DATE", "PAYABLE DATE",
               "DIVIDEND ($)", "SHORT TERM CAPITAL GAIN ($)", "LONG TERM CAPITAL GAIN ($)", "FREQUENCY"]
    strings = headers + ["BIL", "01/03/2024"]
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


def eodhd(folder, actions=True):
    bars = [dict(date=day, open=p, high=p, low=p, close=p, volume=5, adjusted_close=99)
            for day, p in zip(DAYS, (200, 99))]
    responses = {"eod": bars[::-1]}
    if actions:
        responses.update(div=[dict(date=DAYS[1], currency="USD", unadjustedValue=1, value=8)],
                         splits=[dict(date=DAYS[1], split="2/1")])
    receipt = dict(source="EODHD", status="collected", files={})
    for kind, rows in responses.items():
        data = json_bytes(rows)
        name = f"QQQ-{kind}.json"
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
