"""Synthetic price disputes and evidence. No network or private data required."""

import unittest
from datetime import date
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quantlab import dividend_closes as dc
from quantlab.codec import json_bytes
from quantlab.dividend_closes import _event, _review, _sources


class DividendCloseTests(unittest.TestCase):
    days = ["2010-06-17", "2010-06-18", "2010-06-21", "2010-06-22"]

    def event(self, a, b, quotes):
        prior, day = self.days[:2]
        base = dict(close="100", adjusted_close="100")
        return _event("SPY", prior, day, {prior: base, day: dict(close=a, adjusted_close=a)},
                      {prior: base, day: dict(close=b, adjusted_close=b)}, "1", None,
                      [dict(close=q, basis="secondary") for q in quotes])

    def test_evidence_requires_a_common_match_and_preserves_half_cent_ambiguity(self):
        cases = [
            ("100", "100.001", ["100"], "CENT_AGREEMENT"),
            ("100", "100.005", ["100"], "AMBIGUOUS"),
            ("100.004", "100.006", ["100.005"], "AMBIGUOUS"),
            ("100", "101", ["100", "100", "101"], "NO_COMMON_MATCH"),
            ("100", "101", ["100.1"], "NO_COMMON_MATCH"),
            ("100", "101", ["100.005"], "EODHD_ONLY_MATCH"),
            ("100", "101", ["101"], "MARILUX_ONLY_MATCH"),
            ("100", "101", [], "NO_OBSERVATION"),
        ]
        for a, b, quotes, expected in cases:
            with self.subTest(expected=expected):
                result = self.event(a, b, quotes)
                self.assertEqual(result["disposition"], expected)
                self.assertEqual(result["common_matches"] is None, not quotes)
                self.assertEqual(result["marilux"]["close"], b)

    def test_daily_direction_and_reinvested_units_are_separate(self):
        row = self.event("98", "100", ["98"])
        self.assertEqual(row["eodhd"]["reinvested_bp"], "-100.000000")
        self.assertEqual(row["marilux"]["reinvested_bp"], "100.000000")
        self.assertEqual(row["marilux"]["adjusted_minus_price_only_bp"], "0.000000")
        self.assertEqual(row["marilux"]["adjusted_minus_backward_bp"], "-101.010101")
        self.assertIsNone(row["staged_cash"])
        self.assertEqual(row["staged_cash_status"], "MISSING")
        self.assertIsNone(row["staged_minus_issuer_daily_bp"])
        # Holding 98 and 100 shares respectively makes both reinvestments exact.
        gap = 10_000 * (Fraction(99 * 100, 101 * 98) - 1)
        self.assertTrue(gap <= Fraction(row["reinvestment_spread_bp"]) < gap + Fraction(1, 10**6))

    def test_review_discovers_only_interior_disputed_cash_dates(self):
        first, day, later, last = self.days
        bars = [dict(date=d, close="100", adjusted_close="100") for d in self.days]
        paired = [dict(r) for r in bars]
        paired[1]["close"], paired[2]["close"] = "101", "103"
        panel = dict(bars=bars, dividends=[dict(date=day), dict(date=last)], splits=[])
        ledger = SimpleNamespace(first=first, through=last, rows={day: "1", last: "1"})
        staged = {last: "1"}

        def review():
            return _review("SPY", self.days, panel, paired, ledger, staged, {})

        event, = review()
        self.assertEqual(event["date"], day)
        self.assertIsNone(event["staged_cash"])
        self.assertEqual(event["disposition"], "NO_OBSERVATION")
        staged[later] = "1"
        with self.assertRaisesRegex(ValueError, "coverage"):
            review()
        del staged[later]
        panel["splits"].append(dict(date=day))
        with self.assertRaisesRegex(ValueError, "split"):
            review()
        paired[-1]["close"] = "101"
        with self.assertRaisesRegex(ValueError, "terminal"):
            review()
        del paired[1]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            review()

    def test_supplemental_observations_stay_scoped_to_symbol_and_session(self):
        key = "IEF", "2007-09-04"
        quote = dict(close="84", basis="listing_close", source="https://example.com", document_sha256="a"*64)
        evidence = _sources({key[1]: {"close": "83.650001"}}, [(key, quote)])
        self.assertEqual([r["close"] for r in evidence[key]], ["83.65", "83.650001", "84"])
        self.assertNotIn(("SPY", key[1]), evidence)
        self.assertNotIn(quote, evidence["IEF", "2007-11-01"])
        with self.assertRaisesRegex(ValueError, "Repeated quote"):
            _sources({}, [(key, quote), (key, dict(quote, source="https://example.org", close="83"))])

    def test_separate_trade_bases_and_different_cash(self):
        prior, day = self.days[:2]
        a = {prior: dict(close="98", adjusted_close="98"), day: dict(close="101", adjusted_close="101")}
        b = {prior: dict(close="100", adjusted_close="100"), day: dict(close="102", adjusted_close="102")}
        result = _event("SPY", prior, day, a, b, "1", "0.99",
                        [dict(basis="listing_close", close="101"), dict(basis="consolidated_last", close="102")])
        self.assertEqual(result["matches_by_basis"], {"listing_close": ["eodhd"], "consolidated_last": ["marilux"]})
        self.assertEqual(result["common_matches"], [])
        self.assertFalse(result["prior_closes_agree"])
        self.assertEqual(result["staged_cash_status"], "DIFFERENT")
        self.assertEqual(result["staged_minus_issuer_daily_bp"], "-1.000000")

    def test_action_review_is_bound_to_the_same_inputs_and_cannot_grant_approval(self):
        first, day, _, last = self.days
        ledger = SimpleNamespace(first=first, through=last, rows={day: "1"})
        bars = [dict(date=d, close="100", adjusted_close="100") for d in self.days]
        paired = [dict(r) for r in bars]
        paired[1]["close"] = "101"
        panel = dict(bars=bars, dividends=[dict(date=day)], splits=[])
        manifest = dict(through=dc.LAST, normalized_sha256="test")
        action = dict(status="BOUNDED", zero_cash_compatible=False)
        review = dict(issuer_sha256="issuer", start=date.fromisoformat(dc.FIRST),
                      through=date.fromisoformat(dc.LAST), capture_issues=["flag"], split_basis="conditional",
                      funds={symbol: dict(events={day: action}) for symbol in dc.SYMBOLS})
        staged = {symbol: {day: "1"} for symbol in dc.SYMBOLS}
        ledgers = {symbol: dict(dividends=ledger) for symbol in dc.SYMBOLS}
        pairs = {symbol: paired if symbol == "SPY" else bars for symbol in dc.SYMBOLS}
        panels = dict.fromkeys(dc.SYMBOLS, panel)
        check_sources = Mock()
        with patch.multiple(dc, _read=lambda _: b"", _public=lambda _: {}, check_staged_sources=check_sources,
                            treasury_actions=lambda *args: review, _pair=lambda *args: pairs,
                            _blob=lambda _, k: json_bytes(panels if k == "test" else manifest),
                            _window=lambda *args: (None, self.days), _replay=lambda *args: (None, None, staged, None),
                            _read_evidence=lambda *args: ("issuer", "issuer", ledgers)):
            args = Path("."), "snapshot", "pair", "dividends", "events", "csv"
            result = dc.investigate(*args)
            check_sources.assert_called_once_with(args[0], ledgers, "pair", "dividends")
            row, = result["events"]
            self.assertEqual(row["eodhd_implied_cash"], action)
            self.assertEqual(result["capture_issues"], ["flag"])
            self.assertFalse(result["research_authorized"] or result["corrections_applied"])
            self.assertEqual(result["status"], "REVIEW")
            review["issuer_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed"):
                dc.investigate(*args)
