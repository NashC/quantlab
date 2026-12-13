"""Per-fund gates across independent synthetic captures and action revisions."""

import argparse
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab import etf_qualification as gate
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_inventory import stage
from quantlab.history_qualification import qualify
from quantlab.records import now
from test_history import DAYS as JANUARY, END as CUTOFF, eodhd, issuer
from test_history_qualification import DAYS, END, RETRIEVED, independent, paired

START = date.fromisoformat(DAYS[0])


class IndividualTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.events = independent(self.base / "events")

    def paired(self, symbols=("SPY", "QQQ"), **kwargs):
        folder = paired(self.base / symbols[0], symbols, **kwargs)
        return capture(self.home, "Marilux", [folder], END)[0]

    def reference(self, symbol, prices):
        folder = self.base / (symbol + "-ref")
        folder.mkdir()
        bars = [dict(date=day, open=p, high=p, low=p, close=p, adjusted_close=p, volume=10)
                for day, p in zip(DAYS, prices)]
        name = symbol + "-eod.json"
        data = json_bytes(bars)
        (folder / name).write_bytes(data)
        meta = dict(sha256=digest(data), rows=len(bars), first=DAYS[0], through=DAYS[-1], received=RETRIEVED)
        (folder / "receipt.json").write_bytes(json_bytes(dict(source="EODHD", status="collected", files={name: meta})))
        return capture(self.home, "EODHD", [folder], END)[0]

    def check(self, key, refs=(), **kwargs):
        return gate.assess(self.home, [key], start=START, through=END, references=refs,
                           evidence=self.events, **kwargs)

    def test_partial_pass_is_reproducible_keeps_capture_digest_and_cannot_promote(self):
        key = self.paired(bad_volume=True)
        refs = [self.reference("SPY", [100, 100]), self.reference("QQQ", [102, 102])]
        result = self.check(key, refs)
        self.assertEqual(result, self.check(key, reversed(refs)))
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["passing"], ["QQQ"])
        self.assertEqual(result["funds"]["SPY"]["volume"]["status"], "REVIEW")
        self.assertFalse(result["research_authorized"])
        report = qualify(self.home, key, start=START, through=END, symbols=["SPY", "QQQ"], evidence=self.events)
        self.assertEqual(result["captures"][key]["qualification_sha256"], digest(json_bytes(report)))
        self.assertFalse((self.home / "history" / "releases").exists())

    def test_missing_incomplete_or_disagreeing_reference_blocks_a_clean_core_report(self):
        key = self.paired()
        refs = [self.reference("SPY", [100, 99]), self.reference("QQQ", [102])]
        result = self.check(key, refs)
        self.assertEqual(result["passing"], [])
        for symbol, status in (("SPY", "REVIEW"), ("QQQ", "INCOMPLETE")):
            fund = result["funds"][symbol]
            self.assertEqual(fund["qualification_status"], "PASS")
            self.assertEqual(fund["close_comparison"]["status"], status)
        self.assertEqual(self.check(key)["passing"], [])

    def test_missing_evidence_and_selected_fund_scope(self):
        key = self.paired()
        ref = self.reference("QQQ", [102, 102])
        result = gate.assess(self.home, [key], start=START, through=END, references=[ref], symbols=["QQQ"])
        self.assertFalse(result["passing"])
        self.assertEqual(result["funds"]["QQQ"]["independent_events"]["status"], "UNVERIFIED")
        scoped = self.check(key, [ref], symbols=["QQQ"])
        self.assertEqual(scoped["status"], "PASS")
        self.assertEqual(set(scoped["funds"]), {"QQQ"})
        self.assertFalse(scoped["research_authorized"])
        with self.assertRaisesRegex(ValueError, "candidate capture"):
            self.check(key, symbols=["SPY", "BIL"])

    def test_inventory_excludes_invalid_bars_and_cannot_clear_a_gate(self):
        folder = self.base / "delivery"
        folder.mkdir()
        name = "QQQ_day_raw_2007-05-30_2007-05-31.zip"
        key = self.reference("QQQ", [100, 101])
        for low, expected in [(0, "INCOMPLETE"), (98, "AGREE")]:
            with ZipFile(folder / name, "w") as archive:
                archive.writestr(name.replace(".zip", ".csv"), "date,open,high,low,close,volume\n"
                                 f"{DAYS[0]},100,100,{low},100,8\n{DAYS[1]},101,101,101,101,8\n")
            inv, _ = stage(self.home, folder, END)
            fund = self.check(key, inventory=inv)["funds"]["QQQ"]
            self.assertEqual(fund["close_comparison"]["status"], expected)
            self.assertEqual(fund["close_comparison"]["rejected_dates"], [] if low else [DAYS[0]])
            self.assertIn("Staged reference is diagnostic only", fund["blockers"])
        with self.assertRaisesRegex(ValueError, "different provider"):
            self.check(self.paired(("QQQ",)), inventory=inv)

    def test_sponsor_requires_digest_and_preserves_missing_dates(self):
        key = self.reference("GLD", [100, 101])
        path = self.base / "issuer.xlsx"
        path.write_bytes(b"invented workbook")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check(key, gld_workbook=path, gld_sha256="f" * 64)
        with patch.object(gate, "gld_prices", return_value=[
                dict(date=DAYS[0], close="100", volume="0"), dict(date=DAYS[1], close="101", volume="10")]):
            report = self.check(key, gld_workbook=path, gld_sha256=digest(path.read_bytes()))
        fund = report["funds"]["GLD"]
        self.assertEqual(fund["close_comparison"]["coverage"]["reference"]["missing_examples"], [DAYS[0]])
        self.assertIn("Sponsor workbook is diagnostic only", fund["blockers"])

    def test_rejects_ambiguous_ownership_unrelated_pins_and_tampering(self):
        key = self.paired()
        ref = self.reference("SPY", [100, 100])
        for keys, refs in (([key, key], []), ([key], [key]), ([key], [ref, ref])):
            with self.assertRaises(ValueError):
                gate.assess(self.home, keys, start=START, through=END, references=refs)
        with self.assertRaisesRegex(ValueError, "current correction"):
            self.check(key, corrections=["a" * 64])
        second = self.paired(("QQQ", "SPY"))
        with self.assertRaisesRegex(ValueError, "different price provider"):
            self.check(key, [second])
        with self.assertRaisesRegex(ValueError, "capture cutoffs"):
            gate.assess(self.home, [key], start=START, through=date(2007, 6, 1))
        root = self.home / "history"
        manifest = json.loads((root / "snapshots" / ref).read_bytes())
        (root / "objects" / manifest["normalized_sha256"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check(key, [ref])

    def test_correction_tips_are_automatic_snapshot_specific_and_time_scoped(self):
        key = self.paired(("SPY",))
        ref = self.reference("SPY", [100, 100])
        tip = "a" * 64
        entry = dict(kind="cash", date=DAYS[-1], before="1", after=None, status="OPEN")
        receipt = dict(snapshot_sha256=ref, symbol="SPY", entries=[entry])
        with patch.object(gate.action_corrections, "tips", return_value={(ref, "SPY"): tip}), \
                patch.object(gate.action_corrections, "replay", return_value=receipt):
            self.assertEqual(self.check(key, [ref])["passing"], [])
            entry.update(status="CORRECTED")
            self.assertEqual(self.check(key, [ref], corrections=[tip])["passing"], [])
            entry.update(status="CONFIRMED")
            self.assertEqual(self.check(key, [ref])["passing"], ["SPY"])
            entry.update(status="OPEN", date=DAYS[0])
            self.assertEqual(self.check(key, [ref])["passing"], ["SPY"])
            receipt.update(snapshot_sha256=key)
            with self.assertRaisesRegex(ValueError, "does not match"):
                self.check(key, [ref])
        with patch.object(gate.action_corrections, "tips", side_effect=[{}, {(ref, "SPY"): tip}]):
            with self.assertRaisesRegex(ValueError, "tips changed"):
                self.check(key, [ref])

    def test_post_window_split_but_not_later_cash_blocks_share_unit_check(self):
        entries = [dict(kind=kind, date="2007-06-01", before="1.5", after="1.5", status="OPEN")
                   for kind in ("cash", "split")]
        receipt = dict(snapshot_sha256="key", symbol="SPY", entries=entries)
        fund = dict(corrections=[], blockers=[])
        with patch.object(gate.action_corrections, "replay", return_value=receipt):
            gate._corrections(self.home, {("key", "SPY"): "tip"}, {"SPY": fund}, DAYS,
                              {"key": {"through": "2007-06-01"}})
        self.assertEqual(fund["corrections"][0]["in_scope"], [entries[-1]])
        self.assertTrue(fund["blockers"])

    def test_cash_screen_keeps_absence_zero_and_threshold_distinct(self):
        panel = dict(dividends=[dict(date=day, amount="1") for day in ("2007-05-30", "2007-05-31", "2007-06-01")])
        workbook = {"2007-05-30": Decimal("1.0005"), "2007-05-31": Decimal("0")}
        flags = gate._cash_check(panel, workbook, "2007-05-29", "2007-06-01")["conflicts"]
        self.assertEqual([r["issuer"] for r in flags], [0, None])

    def test_clean_archive_session_coverage_and_workbook_check_never_authorize(self):
        key, _ = capture(self.home, "EODHD", [eodhd(self.base, symbol="XHB")], CUTOFF)
        workbook = issuer(self.base / "issuer", "XHB") / "distributions.xlsx"
        parser = argparse.ArgumentParser()
        gate.arguments(parser.add_subparsers())
        args = parser.parse_args(["etf-qualification", "--snapshot", key, "--state-street", str(workbook),
                                  "--start", JANUARY[0], "--through", JANUARY[1]])
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as exc:
            gate.run(args, self.home)
        self.assertEqual(exc.exception.code, 2)
        report = json.loads(out.getvalue())
        self.assertEqual(report["state_street_sha256"], digest(workbook.read_bytes()))
        fund = report["funds"]["XHB"]
        self.assertEqual(fund["qualification_status"], "ARCHIVE_ONLY")
        self.assertEqual(fund["coverage"]["status"], "PASS")
        self.assertEqual(fund["cash_screen"]["conflicts"], [dict(date=JANUARY[1], provider="1", issuer="0.75")])
        self.assertEqual(fund["status"], "BLOCKED")
        self.assertFalse(report["research_authorized"])

    def test_real_revision_chain_and_evidence_are_replayed_before_reporting(self):
        key, _ = capture(self.home, "EODHD", [eodhd(self.base, symbol="XHB")], CUTOFF)
        path = self.base / "decision.json"
        file = self.base / "notice.pdf"
        file.write_bytes(b"invented corporate action notice")
        source = dict(file=file.name, sha256=digest(file.read_bytes()), url="https://example.com/notice.pdf",
                      locator="page 1", type="issuer")
        change = dict(kind="cash", date=JANUARY[1], before="1", after="1", status="OPEN", reason="Check terms",
                      sources=[source])

        def record(previous):
            path.write_bytes(json_bytes(dict(schema=1, snapshot_sha256=key, symbol="XHB", previous_sha256=previous,
                                             decided_at_utc=now().isoformat(), changes=[change])))
            return gate.action_corrections.review(self.home, path, record=True)["correction_sha256"]

        def assess(*pins):
            return gate.assess(self.home, [key], start=date.fromisoformat(JANUARY[0]),
                               through=CUTOFF, corrections=pins)["funds"]["XHB"]

        original = record(None)
        self.assertEqual(assess()["corrections"][0]["tip_sha256"], original)
        change.update(after="0.75", status="CORRECTED")
        current = record(original)
        with self.assertRaisesRegex(ValueError, "current correction"):
            assess(original)
        actual = assess(current)
        self.assertEqual(actual["corrections"][0]["in_scope"][0]["after"], "0.75")
        self.assertTrue(any("corrected action" in reason for reason in actual["blockers"]))
        (self.home / "history" / "objects" / source["sha256"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            assess()
