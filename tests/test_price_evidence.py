"""Reconcile synthetic history diagnose results without certifying prices."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from quantlab.bar_diagnostics import diagnose_bars
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_compare import diagnose_snapshot
from quantlab.price_evidence import _reconcile_bytes, reconcile
from test_history import eodhd, END

DAYS = ["2024-01-05", "2024-01-08", "2024-01-09"]
PRESS = "symbol,date,close,change,source,pdf_sha256\n"
OTHER = "symbol,date,close,basis,source,document_sha256\n"
PRINT = "IWM,2024-01-08,101.00,+1.00,https://example.org/paper#page=3," + "a" * 64 + "\n"


def report(*, split=False, compare=True):
    def bar(day, price):
        return dict(date=day, open=price, high=price, low=price, close=price, adjusted_close=price, volume="1")
    first, other = ("200", "200.01") if split else ("100", "100.01")
    left = [bar(d, p) for d, p in zip(DAYS, [first, "101", "100"])]
    right = [dict(date=d, close=p, volume="1") for d, p in zip(DAYS, [other, "99", "100"])]
    fund = diagnose_bars(left, sessions=DAYS, dividends=[], splits=[dict(date=DAYS[1], ratio="2")] if split else [],
                         reference=right if compare else None, all_differences=True)
    return dict(schema=2, purpose="bar_diagnostics_only", research_authorized=False,
                calendar="XNYS", start=DAYS[0], through=DAYS[-1], funds={"IWM": fund},
                candidate=dict(provider="EODHD", snapshot="f" * 64),
                reference=dict(provider="Marilux") if compare else None)


class PriceEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.diagnostic, self.quotes, self.additional = [Path(tmp.name) / n for n in ("report", "quotes", "other")]
        self.diagnostic.write_bytes(json_bytes(report()))
        self.quotes.write_text(PRESS + PRINT)

    def test_deduplicate_shared_endpoint_and_keep_uncertain_prior(self):
        result = reconcile([self.diagnostic], quotes=self.quotes)
        self.assertEqual(result["inputs"]["quotes"], digest(self.quotes.read_bytes()))
        self.assertEqual(result["summary"], dict(reversals=2, unique_endpoints=3, material_endpoints=2,
                                                material_by_tier=dict(inferred=1, printed=1), both_direct=0))
        prior, current, last = result["endpoints"]
        self.assertEqual(current["affected"], DAYS[1:])
        self.assertEqual(current["observations"][0]["matches"], ["candidate"])
        self.assertEqual(prior["observations"][0]["matches"], ["candidate", "reference"])
        self.assertEqual(prior["observations"][0]["source_date"], DAYS[1])
        self.assertFalse(last["material"])
        first = next(i for i in result["intervals"] if i["date"] == DAYS[1])
        self.assertEqual(first["candidate_bp"], "100")
        self.assertEqual(first["candidate_with_reference_current_bp"], "-100")
        self.assertFalse(result["research_authorized"])

    def test_no_implied_price_across_split_or_missing_ledger(self):
        for split in (True, False):
            d = report(split=split)
            if not split:
                d["funds"]["IWM"]["adjustments"] = None
                d["funds"]["IWM"]["closes"]["split_basis"] = "unadjusted"
            self.diagnostic.write_bytes(json_bytes(d))
            result = reconcile([self.diagnostic], quotes=self.quotes)
            self.assertEqual(result["endpoints"][0]["tier"], "missing")
            self.assertEqual(next(i for i in result["intervals"] if i["date"] == DAYS[1])["candidate_bp"], "100")

    def test_archive_rebuild_rejects_changed_diagnostics(self):
        base = self.diagnostic.parent
        home = base / "home"
        key, _ = capture(home, "EODHD", [eodhd(base)], END)
        raw = diagnose_snapshot(home, key, symbols=["QQQ"], start=date(2024, 1, 2),
                                through=END, all_differences=True)
        self.diagnostic.write_bytes(json_bytes(raw))
        checked = reconcile([self.diagnostic], archive=home)
        self.assertTrue(checked["diagnostics_replayed"])
        self.assertFalse(checked["research_authorized"])
        raw["funds"]["QQQ"]["limitations"].append("altered")
        self.diagnostic.write_bytes(json_bytes(raw))
        with self.assertRaisesRegex(ValueError, "differs from archived"):
            reconcile([self.diagnostic], archive=home)

    def test_signed_move_checks_both_prices_change_and_action_coverage(self):
        def check(rows, actions):
            self.quotes.write_text(PRESS + rows)
            result = _reconcile_bytes([self.diagnostic.read_bytes()], quotes=self.quotes, additional=None,
                                      archived_actions={"IWM": actions})
            first = next(i for i in result["intervals"] if i["date"] == DAYS[1])
            return first["signed_move_match"], result["endpoints"][0]["tier"]

        self.assertEqual(check(PRINT, set()), ("candidate", "inferred"))
        self.assertEqual(check(PRINT, {DAYS[1]}), ("action_or_missing_ledger", "missing"))
        self.assertEqual(check(PRINT.replace("+1.00", "+0.99"), set())[0], "inconclusive")
        self.assertEqual(check(PRINT.replace("+1.00", "-1.00"), set())[0], "inconclusive")
        contrary = PRINT.replace(DAYS[1], DAYS[0]).replace("101.00", "100.01")
        self.assertEqual(check(PRINT + contrary, set())[0], "inconclusive")

    def test_contradictory_primary_claim_remains_under_review(self):
        self.additional.write_text(OTHER + "IWM,2024-01-08,99,listing_close,https://example.org/auction," +
                                   "b" * 64 + "\nIWM,2024-01-05,100,secondary,https://example.org/other,\n")
        result = reconcile([self.diagnostic], quotes=self.quotes, additional=self.additional)
        middle = result["endpoints"][1]
        self.assertEqual(middle["tier"], "primary_claim")
        self.assertTrue(middle["no_common_match"])
        self.assertIn("corrected_close", middle["missing_records"])
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["source_authentication"], "unverified")

    def test_unavailable_comparison_distinct_from_agreement(self):
        self.diagnostic.write_bytes(json_bytes(report(compare=False)))
        result = reconcile([self.diagnostic], quotes=self.quotes)
        self.assertIn("no_reference", result["funds"]["IWM"]["limitations"])
        self.assertIsNone(result["funds"]["IWM"]["compared"])
        self.assertIsNone(result["funds"]["IWM"]["reversals"])
        self.assertEqual(result["unused_quotes"], [("IWM", DAYS[1])])

    def test_inconsistent_or_incomplete_diagnostics_fail(self):
        for edit in ("sample", "omitted", "adjacency", "shared", "sign"):
            d = report()
            fund = d["funds"]["IWM"]
            flips = fund["findings"]["price_return_direction_flip"]["examples"]
            if edit == "sample":
                fund["example_limit"] = 5
            elif edit == "omitted":
                flips.pop()
            elif edit == "adjacency":
                flips[1]["prior"] = DAYS[0]
            elif edit == "shared":
                flips[1]["closes"]["candidate"][0] = "102"
            else:
                flips[0]["closes"]["reference"][1] = "101"
            self.diagnostic.write_bytes(json_bytes(d))
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                reconcile([self.diagnostic])

    def test_inconsistent_diagnostic_totals_and_returns_are_rejected(self):
        for field in ("compared", "intervals", "count", "snapshot", "split_basis", "bp", "threshold"):
            d = report()
            fund = d["funds"]["IWM"]
            group = fund["findings"]["price_return_direction_flip"]
            if field == "compared":
                fund["closes"]["compared"] = 4
            elif field == "intervals":
                fund["closes"]["price_returns"]["compared"] = 1
            elif field == "count":
                group["count"] = 2.0
            elif field == "snapshot":
                d["reference"]["snapshot"] = d["candidate"]["snapshot"]
            elif field == "split_basis":
                fund["closes"]["split_basis"] = "unadjusted"
            elif field == "bp":
                group["examples"][0]["gap_bp"] = "0"
            else:
                group["examples"][0]["over_one_bp"] = False
            self.diagnostic.write_bytes(json_bytes(d))
            with self.subTest(field=field), self.assertRaises(ValueError):
                reconcile([self.diagnostic])

    def test_bad_sources_fail(self):
        for row in (PRINT * 2, PRINT.replace("101.00", "NaN"), PRINT.replace("https://", "https://u@"),
                    PRINT.replace("a" * 64, "bad"), PRINT.replace("+1.00", "-1.001")):
            self.quotes.write_text(PRESS + row)
            with self.subTest(row=row), self.assertRaises(ValueError):
                reconcile([self.diagnostic], quotes=self.quotes)
        for basis in ("listing_close", "NAV"):
            self.additional.write_text(OTHER + f"IWM,2024-01-08,99,{basis},https://example.org/tape,\n")
            with self.assertRaises(ValueError):
                reconcile([self.diagnostic], additional=self.additional)
        with self.assertRaises(ValueError):
            reconcile([self.diagnostic, self.diagnostic])
