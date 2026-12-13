"""Synthetic issuer periods and overlapping action receipts."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from quantlab.action_evidence import audit_evidence
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_qualification import qualify
from test_history import eodhd
from test_history_qualification import paired
from test_history_workbooks import workbook

FIRST, EX, LAST = "2024-01-02", "2024-01-03", "2024-01-04"
START, END = date.fromisoformat(FIRST), date.fromisoformat(LAST)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.folder = self.base / "issuer"
        self.folder.mkdir()
        self.symbols = ("SPY", "IEF", "BIL")
        self.funds = {symbol: dict(dividends=self.entry(symbol, "cash", FIRST, LAST),
                                   splits=dict(periods=[self.entry(symbol, "a", FIRST, EX),
                                                        self.entry(symbol, "b", LAST, LAST)]))
                      for symbol in self.symbols}

    def entry(self, symbol, stem, first, through, *rows, data=None):
        name = f"{symbol}-{stem}"
        host = {"IEF": "ishares", "QQQ": "invesco"}.get(symbol, "ssga")
        data = data or f"Synthetic {name}".encode()
        (self.folder / name).write_bytes(data)
        return dict(first=first, through=through, received=f"{through}T23:00:00Z",
                    basis="ex_date_usd_per_new_share" if stem.startswith("cash") else "new_per_old",
                    file=name, url=f"https://www.{host}.com/{name}", sha256=digest(data), rows=list(rows))

    def save(self):
        (self.folder / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds=self.funds)))
        return self.folder

    def audit(self, *others, **kwargs):
        defaults = dict(start=START, through=END)
        return audit_evidence([self.save(), *others], **(defaults | kwargs))

    def test_qualification_requires_each_original_and_checks_split_units(self):
        sample = paired(self.base / "prices", self.symbols, days=(FIRST, EX, LAST), retrieved=LAST + "T22:30:00Z")
        home = self.base / "archive"
        key, _ = capture(home, "Marilux", [sample], END)

        def check():
            return qualify(home, key, evidence=self.save(), symbols=self.symbols, start=START, through=END)

        periods = self.funds["IEF"]["splits"]["periods"]
        result = check()
        self.assertEqual(result["status"], "PASS")
        report = result["independent_events"]["funds"]["IEF"]["evidence"]["splits"]
        self.assertEqual(report["document_sha256"], [p["sha256"] for p in periods])
        self.assertEqual(report["sha256"], digest(json_bytes(periods)))
        periods[1]["rows"] = [dict(date=LAST, ratio="2")]
        result = check()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(len(result["funds"]["IEF"]["volume"]["flags"]), 2)
        (self.folder / periods[1]["file"]).write_bytes(b"revised")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            check()

    def test_no_gaps_overlaps_duplicate_documents_or_schedules(self):
        splits = self.funds["SPY"]["splits"]
        a, b = splits["periods"]
        for periods in ([], [b, a], [dict(a, through=FIRST), b], [a, dict(b, first=EX)],
                        [a, dict(a, first=LAST, through=LAST, received=b["received"])],
                        [a, dict(b, schedule={})]):
            with self.subTest(periods=periods), self.assertRaises(ValueError):
                splits["periods"] = periods
                self.audit()

    def test_cross_period_workbook_checks_use_share_basis_at_vintage(self):
        text = workbook().replace("iShares MSCI Emerging Markets ETF", "iShares 7-10 Year Treasury Bond ETF")
        early = self.entry("IEF", "cash.xls", FIRST, EX, dict(date=EX, amount="0.1"), data=text.encode())
        late = self.entry("IEF", "cash2", LAST, LAST, dict(date=LAST, amount="1"))
        self.funds["IEF"]["dividends"] = dict(periods=[early, late])
        self.funds["IEF"]["splits"]["periods"][1]["rows"] = [dict(date=LAST, ratio="2")]
        self.assertEqual(self.audit()["status"], "COVERED")
        early["received"] = late["received"]
        with self.assertRaisesRegex(ValueError, "Reviewed cash"):
            self.audit()
        early["rows"][0]["amount"] = "0.2"
        self.assertEqual(self.audit()["status"], "COVERED")
        later = self.funds["IEF"]["splits"]["periods"][1]
        later.update(file=early["file"], sha256=early["sha256"])
        with self.assertRaisesRegex(ValueError, "cannot certify splits"):
            self.audit()

    def test_no_splicing_or_counting_later_cash_in_a_shorter_study(self):
        other = self.base / "other"
        other.mkdir()
        original = self.funds["BIL"]["splits"]["periods"].pop()
        (other / original["file"]).write_bytes((self.folder / original["file"]).read_bytes())
        (other / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds={"BIL": dict(splits=original)})))
        self.assertEqual(self.audit(through=date.fromisoformat(EX))["status"], "COVERED")
        report = self.audit(through=date.fromisoformat(EX), split_through=END)
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["funds"]["BIL"]["splits"]["uncovered"][0]["first"], LAST)
        both = self.audit(other)
        self.assertEqual(both["funds"]["BIL"]["splits"]["uncovered"], [])
        self.assertFalse(both["complete_records"])
        self.assertFalse(both["research_authorized"])
        self.assertEqual(both["status"], "INCOMPLETE")
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.audit(self.folder)

    def test_bil_notice_supports_one_session_only(self):
        start, ex, end = "2017-11-29", "2017-11-30", "2017-12-01"
        params = dict(start=date.fromisoformat(start), through=date.fromisoformat(end), symbols=["BIL"])
        notice = self.entry("BIL", "notice", ex, ex, dict(date=ex, ratio="0.50"))
        notice["url"] = "https://www.ssga.com/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf"
        splits = [notice, self.entry("BIL", "later", end, end)]
        self.funds = {"BIL": dict(splits=dict(periods=splits), dividends=self.entry("BIL", "cash", start, end))}
        report = self.audit(**params)
        self.assertEqual(report["status"], "COVERED")
        support = report["funds"]["BIL"]["splits"]
        records = list(report["sources"])
        self.assertEqual(support["split_events"], [dict(date=ex, new_per_old="0.50", records=records)])
        self.assertEqual(support["no_split_ranges"], [dict(first=end, last=end, sessions=1, records=records)])
        notice["first"] = start
        with self.assertRaisesRegex(ValueError, "BIL notice"):
            self.audit(**params)
        splits[0] = self.entry("BIL", "no-action", start, ex)
        result = self.audit(**params)
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["funds"]["BIL"]["splits"]["conflicts"][0]["date"], ex)
        self.assertEqual(result["funds"]["BIL"]["splits"]["split_events"], [])
        self.assertEqual(result["funds"]["BIL"]["splits"]["no_split_ranges"][0]["first"], end)

    def test_split_support_clips_to_sessions_and_separates_witnesses_and_gaps(self):
        self.funds = {"IEF": dict(splits=self.entry("IEF", "a", FIRST, "2024-01-11",
                                  dict(date=FIRST, ratio="2"), dict(date="2024-01-09", ratio="3")))}
        other = self.base / "other"
        other.mkdir()
        second = self.entry("IEF", "b", "2024-01-05", "2024-01-10", dict(date="2024-01-09", ratio="3.0"),
                            dict(date="2024-01-10", ratio="2"))
        (self.folder / second["file"]).rename(other / second["file"])
        (other / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds={"IEF": dict(splits=second)})))
        report = self.audit(other, symbols=["IEF"], split_through=date(2024, 1, 12))
        split = report["funds"]["IEF"]["splits"]
        issuer = digest((self.folder / "evidence.json").read_bytes())
        both = sorted(report["sources"])
        self.assertEqual(split["no_split_ranges"], [
            dict(first=EX, last=LAST, sessions=2, records=[issuer]),
            dict(first="2024-01-05", last="2024-01-08", sessions=2, records=both),
            dict(first="2024-01-11", last="2024-01-11", sessions=1, records=[issuer]),
        ])
        self.assertEqual([item["date"] for item in split["split_events"]], ["2024-01-09"])
        self.assertEqual(split["split_events"][0]["records"], both)
        self.assertEqual([item["first"] for item in split["unverified"]], ["2024-01-10", "2024-01-12"])
        self.assertEqual(report, audit_evidence([other, self.folder], symbols=["IEF"], start=START,
                                               through=END, split_through=date(2024, 1, 12)))

    def test_compare_exact_amounts_and_omissions_only_inside_overlap(self):
        feed = self.base / "secondary"
        feed.mkdir()
        eodhd(feed)
        cash = self.entry("QQQ", "cash", FIRST, LAST, dict(date=EX, amount="1.00"), dict(date=LAST, amount="4"))
        splits = self.entry("QQQ", "split", FIRST, LAST, dict(date=EX, ratio="2"))
        self.funds = {"QQQ": dict(dividends=cash, splits=splits)}
        result = self.audit(feed, symbols=["QQQ"])
        self.assertEqual(result["status"], "COVERED")
        self.assertEqual(result["funds"]["QQQ"]["dividends"]["corroborated_events"], 1)
        self.assertEqual(result["funds"]["QQQ"]["splits"]["corroborated_events"], 1)
        cash["rows"][0]["amount"] = "1.00000000000000001"
        splits["rows"] = []
        result = self.audit(feed, symbols=["QQQ"])
        self.assertEqual(result["status"], "REVIEW")
        for kind in ("dividends", "splits"):
            self.assertEqual([c["date"] for c in result["funds"]["QQQ"][kind]["conflicts"]], [EX])
        with self.assertRaisesRegex(ValueError, "own price feed"):
            self.audit(feed, symbols=["QQQ"], provider="EODHD")
        data = (feed / "QQQ-div.json").read_bytes()
        (self.folder / cash["file"]).write_bytes(data)
        cash["sha256"] = digest(data)
        with self.assertRaisesRegex(ValueError, "reuses"):
            self.audit(feed, symbols=["QQQ"])

    def test_partial_secondary_receipt_flags_prevent_clean_report(self):
        feed = self.base / "secondary"
        feed.mkdir()
        eodhd(feed)
        path = feed / "receipt.json"
        receipt = json.loads(path.read_text())
        path.write_bytes(json_bytes(dict(receipt, status="review")))
        result = self.audit(feed, symbols=["QQQ"])
        self.assertEqual(result["status"], "REVIEW")
        self.assertFalse(result["complete_records"])
        self.assertEqual(result["funds"]["QQQ"]["splits"]["split_events"], [])
        self.assertEqual(result["funds"]["QQQ"]["splits"]["no_split_ranges"], [])

    def test_empty_split_response_needs_actual_prices_for_its_whole_window(self):
        feed = self.base / "secondary"
        feed.mkdir()
        eodhd(feed)
        path = feed / "receipt.json"
        receipt = json.loads(path.read_text())
        split = receipt["files"]["QQQ-splits.json"]
        split.update(sha256=digest(b"[]"), rows=0)
        (feed / "QQQ-splits.json").write_bytes(b"[]")
        path.write_bytes(json_bytes(receipt))
        params = dict(symbols=["QQQ"], start=START, through=date.fromisoformat(EX))
        result = audit_evidence([feed], **params)
        self.assertEqual(result["funds"]["QQQ"]["splits"]["no_split_ranges"][0]["sessions"], 1)
        split.update(through=LAST, received=LAST + "T22:00:00Z")
        path.write_bytes(json_bytes(receipt))
        with self.assertRaisesRegex(ValueError, "matching price sessions"):
            audit_evidence([feed], **params)
        split["through"] = EX
        bars = feed / "QQQ-eod.json"
        original = json.loads(bars.read_bytes())
        for values in ([], original[:1], original * 2, [dict(original[0], high=1), original[1]]):
            raw = json_bytes(values)
            bars.write_bytes(raw)
            receipt["files"][bars.name].update(sha256=digest(raw), rows=len(values))
            path.write_bytes(json_bytes(receipt))
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "EODHD price"):
                audit_evidence([feed], **params)

    def test_spacing_review_applies_even_with_one_contiguous_record(self):
        self.funds["IEF"]["dividends"]["first"] = "2023-01-03"
        result = self.audit(start=date(2023, 1, 3))
        self.assertEqual(result["funds"]["IEF"]["dividends"]["status"], "REVIEW")
        self.assertEqual(result["status"], "REVIEW")

    def test_notice_scope_follows_original_bytes_across_renamed_records(self):
        ex = "2017-11-30"
        notice = self.entry("BIL", "notice", ex, ex, dict(date=ex, ratio="0.5"))
        notice["url"] = "https://www.ssga.com/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf"
        copy = self.entry("SPY", "renamed", FIRST, LAST, data=(self.folder / notice["file"]).read_bytes())
        self.funds["SPY"]["splits"] = copy
        other = self.base / "historical"
        other.mkdir()
        (other / notice["file"]).write_bytes((self.folder / notice["file"]).read_bytes())
        (other / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds={"BIL": dict(splits=notice)})))
        with self.assertRaisesRegex(ValueError, "BIL notice"):
            self.audit(other)
        self.funds["BIL"]["splits"] = notice
        with self.assertRaisesRegex(ValueError, "BIL notice"):
            self.audit()

    def test_covered_but_disputed_sessions_are_not_verified(self):
        source = self.base / "other"
        source.mkdir()
        other = self.entry("IEF", "cash2", FIRST, LAST, dict(date=EX, amount="0.01"))
        (source / other["file"]).write_bytes((self.folder / other["file"]).read_bytes())
        (source / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds={"IEF": dict(dividends=other)})))
        report = self.audit(source)["funds"]["IEF"]["dividends"]
        self.assertEqual(report["status"], "REVIEW")
        self.assertEqual(report["complete_records"], [])
        self.assertEqual(report["uncovered"], [])
        self.assertEqual(report["unverified"], [dict(kind="leading", first=EX, last=EX, sessions=1)])
