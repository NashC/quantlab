"""Neighboring differences must compound without selecting a winning vendor."""

import json
import tempfile
import unittest
from pathlib import Path

from quantlab.bar_diagnostics import diagnose_bars
from quantlab.codec import digest, json_bytes
from quantlab.price_episodes import investigate
from test_price_evidence import DAYS, OTHER, PRESS, PRINT, report


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audit, self.diag, self.quotes, self.extra = [Path(tmp.name) / p for p in "adqe"]
        self.quotes.write_text(PRESS + PRINT)

    def prepare(self, d):
        fund = d["funds"]["IWM"]
        if d["reference"]:
            d["reference"].setdefault("snapshot", "d" * 64)
        row = dict(reference="Marilux paired" if d["reference"] else None,
                   snapshot=d["candidate"]["snapshot"], diagnostic_sha256=digest(json_bytes(fund)))
        self.audit.write_bytes(json_bytes(dict(schema=1, purpose="historical_audit", research_authorized=False,
                                               marilux_snapshot="d" * 64, price_inputs=dict(diagnostics=[digest(json_bytes(d))]),
                                               start=DAYS[0], through=DAYS[-1], funds={"IWM": row})))
        self.diag.write_bytes(json_bytes(d))

    def test_same_direction_gaps_cancel_and_keep_conflicting_quotes(self):
        d = report()
        bars = [dict(date=day, close=p, open=p, high=p, low=p, adjusted_close=p, volume="1")
                for day, p in zip(DAYS, ["98", "101", "110"])]
        ref = [dict(date=x["date"], close=x["close"], volume=x["volume"]) for x in bars]
        ref[1]["close"] = "99"
        d["funds"]["IWM"] = diagnose_bars(bars, sessions=DAYS, dividends=[], splits=[],
                                          reference=ref, all_differences=True)
        self.prepare(d)
        self.extra.write_text(OTHER + "IWM,2024-01-08,99,secondary,https://example.org/news,\n")
        result = investigate(self.audit, [self.diag], self.quotes, self.extra)
        self.assertEqual(result["summary"], dict(intervals=2, episodes=1, material=1, observed=1, no_common_match=1,
                                                 cancels=1, residual_over_one_bp=0))
        self.assertFalse(result["archive_replayed"])
        self.assertEqual(result["incomplete_funds"], [])
        ep, = result["episodes"]
        self.assertEqual(ep["peak_date"], DAYS[2])
        self.assertEqual(ep["compounded_gap_bp"], "0")
        self.assertEqual(ep["endpoints"][1]["common_matches"], [])
        self.assertIsNone(ep["endpoints"][0]["common_matches"])
        self.assertFalse(result["research_authorized"])

    def test_split_applied_once_to_whole_episode(self):
        self.prepare(report(split=True))
        result = investigate(self.audit, [self.diag], self.quotes)
        ep, = result["episodes"]
        self.assertAlmostEqual(float(ep["compounded_gap_bp"]), 10000 / 20001)
        self.assertEqual(ep["endpoints"][1]["common_matches"], ["candidate"])

    def test_small_residual_is_not_exact_cancellation(self):
        self.prepare(report(split=True))
        result = investigate(self.audit, [self.diag])
        ep, = result["episodes"]
        self.assertFalse(ep["cancels"])
        self.assertFalse(ep["residual_over_one_bp"])

    def test_material_residual_and_partial_history(self):
        d = report()
        bars = [dict(date=day, close=p, open=p, high=p, low=p, adjusted_close=p, volume="1")
                for day, p in zip(DAYS, ["100", "101", "102"])]
        ref = [dict(date=day, close="100", volume="1") for day in DAYS[:2]]
        d["funds"]["IWM"] = diagnose_bars(bars, sessions=DAYS, dividends=[], splits=[],
                                          reference=ref, all_differences=True)
        self.prepare(d)
        result = investigate(self.audit, [self.diag])
        self.assertEqual(result["incomplete_funds"], ["IWM"])
        self.assertEqual(result["summary"]["residual_over_one_bp"], 1)
        self.assertEqual(result["funds"]["IWM"]["compared"], 1)

    def test_reference_swap_cannot_reuse_the_same_fund_hash(self):
        diagnostic = report()
        self.prepare(diagnostic)
        diagnostic["reference"]["snapshot"] = "e" * 64
        self.diag.write_bytes(json_bytes(diagnostic))
        with self.assertRaisesRegex(ValueError, "Audit scope"):
            investigate(self.audit, [self.diag])

    def test_matching_hash_cannot_relabel_staged_or_mismatched_reference(self):
        d = report()
        d["reference"]["snapshot"] = "e" * 64
        self.prepare(d)
        with self.assertRaisesRegex(ValueError, "Paired prices"):
            investigate(self.audit, [self.diag])

        d["reference"] = dict(provider="Marilux", inventory="f" * 64)
        self.prepare(d)
        audit = json.loads(self.audit.read_bytes())
        audit["inventory"] = "f" * 64
        self.audit.write_bytes(json_bytes(audit))
        with self.assertRaisesRegex(ValueError, "Diagnostics differ"):
            investigate(self.audit, [self.diag])

    def test_absence_distinct_from_agreement(self):
        self.prepare(report(compare=False))
        result = investigate(self.audit, [self.diag], self.quotes)
        self.assertIsNone(result["funds"]["IWM"])
        self.assertEqual(result["unused_quotes"], [("IWM", DAYS[1])])

    def test_omitted_edited_or_reordered_gaps_and_stale_audit(self):
        for cause in ("omit", "edit", "order", "stale", "duplicate"):
            with self.subTest(cause=cause):
                d = report()
                rows = d["funds"]["IWM"]["findings"]["price_return_over_one_bp"]["examples"]
                if cause == "omit":
                    rows.pop()
                elif cause == "edit":
                    rows[0]["gap_bp"] = "9"
                elif cause == "order":
                    rows.reverse()
                self.prepare(d)
                if cause == "stale":
                    self.diag.write_bytes(json_bytes(report(split=True)))
                if cause == "duplicate":
                    self.quotes.write_text(PRESS + PRINT * 2)
                with self.assertRaises(ValueError):
                    investigate(self.audit, [self.diag], self.quotes)
