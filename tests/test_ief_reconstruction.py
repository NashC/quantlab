"""Synthetic IEF diagnostic tests, without originals or network access."""

import unittest
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from quantlab import ief_reconstruction as ir
from quantlab.codec import digest, json_bytes


class IEFReconstructionTests(unittest.TestCase):
    days = ["2007-08-31", ir._EX, "2007-09-05"]

    def setUp(self):
        self.implied = dict(status="BOUNDED", zero_cash_compatible=False,
                            compatible=dict(issuer=True), new_per_old="1")
        self.adjustments = dict(backward_exceptions_above_one_bp=[
            dict(date=ir._EX, no_cash_gap_bp="0.01")])

    def test_overlay_requires_confirmed_absence_and_keeps_other_amounts(self):
        other = self.days[-1]
        staged = {other: F(3)}
        issuer = {ir._EX: F(ir._CASH), other: F(4)}

        def propose(current, delivery):
            return ir._proposal({}, current, delivery, self.implied, self.adjustments)

        result = propose(issuer, staged)
        self.assertEqual(staged, {other: F(3)})
        self.assertEqual(result["remaining_amount_differences"], [other])
        self.assertEqual(result["overlay_ledger_sha256"], digest(json_bytes({other: "3", ir._EX: ir._CASH})))
        for bad in (issuer, {}, dict(staged, extra=F(5))):
            with self.assertRaisesRegex(ValueError, "omission"):
                propose(issuer, bad)
        with self.assertRaisesRegex(ValueError, "amount"):
            propose({ir._EX: F(3), other: F(4)}, staged)

    def test_ambiguous_or_revised_adjustment_stops_the_proposal(self):
        def propose():
            return ir._proposal({}, {ir._EX: F(ir._CASH)}, {}, self.implied, self.adjustments)

        self.implied["zero_cash_compatible"] = True
        with self.assertRaisesRegex(ValueError, "corroborates"):
            propose()
        self.implied["zero_cash_compatible"] = False
        self.adjustments["backward_exceptions_above_one_bp"][0]["no_cash_gap_bp"] = "1.000001"
        with self.assertRaisesRegex(ValueError, "Marilux"):
            propose()
        self.adjustments["backward_exceptions_above_one_bp"] = []
        with self.assertRaisesRegex(ValueError, "Marilux"):
            propose()

    def test_reinvestment_after_reverse_split_and_entry_fee_peak(self):
        prices = dict(zip(self.days, (100, 200, 250)))
        levels = ir._levels(prices, {ir._EX: F(2)}, {ir._EX: F(1, 2)})
        self.assertEqual(levels, [1, Decimal("1.01"), Decimal("1.2625")])
        _, loss, _ = ir._metrics(levels, "5", 5)
        self.assertEqual(loss, 1 - 1 / Decimal("1.0005"))
        with patch.object(ir, "growth", return_value=F(2)), self.assertRaisesRegex(ValueError, "disagree"):
            ir._levels(prices, {}, {})
        for bad in ({self.days[0]: 1}, {"missing": 1}, {ir._EX: 0}):
            with self.assertRaisesRegex(ValueError, "aligned"):
                ir._levels(prices, bad, {})

    def test_sensitivity_separates_omission_and_prices(self):
        base = dict.fromkeys(self.days, F(100))
        high = dict(base)
        high[ir._EX] = F(200)
        paths = dict(IEF=(base, high, {ir._EX: F(1)}, {}), SPY=(base, base, {}, {}))
        rules = dict(weights=dict(mix=dict(IEF="0.2", SPY="0.8"), equity=dict(SPY="1")),
                     primary_fee_bp="5", sensitivity_fee_bp="15")
        results = ir._sensitivity(paths, rules, self.days, {})
        for fee in ("5", "15"):
            mix = results["mix"][fee]
            self.assertEqual(mix["insert_cash_eodhd"]["terminal_relative_bp"], "20.000000")
            self.assertEqual(mix["insert_cash_marilux"]["terminal_relative_bp"], "10.000000")
            self.assertEqual(mix["insert_cash_marilux"], mix["overlay_minus_staged_marilux"])
            self.assertEqual(mix["issuer_minus_overlay_eodhd"]["terminal_relative_bp"], "0.000000")
            self.assertEqual(mix["marilux_minus_eodhd_with_issuer_cash"]["terminal_relative_bp"],
                             "-9.980040")
            self.assertEqual(results["equity"][fee]["insert_cash_eodhd"]["terminal_relative_bp"], "0.000000")
        self.assertEqual(paths["IEF"][2], {ir._EX: 1})

    def test_replayed_inputs_and_diagnostic_only_status(self):
        bars = [dict(date=d, close="100", adjusted_close="100") for d in self.days]
        panel = dict(bars=bars, splits=[])
        ledger = SimpleNamespace(rows={ir._EX: ir._CASH}, sha256="ledger")
        ledgers = {s: dict(dividends=ledger) for s in ir.SYMBOLS}
        action = dict(issuer_sha256="issuer", funds=dict(IEF=dict(events={ir._EX: self.implied})),
                      start=date.fromisoformat(ir.FIRST), through=date.fromisoformat(ir.LAST),
                      split_basis="conditional", capture_issues=["review"])
        manifest = dict(through=ir.LAST, normalized_sha256="object")
        with patch.multiple(ir, treasury_actions=lambda *_: action,
                            _blob=lambda _, k: json_bytes(dict.fromkeys(ir.SYMBOLS, panel) if k == "object"
                                                          else manifest),
                            _window=lambda *_: (None, self.days),
                            _pair=lambda *_: dict.fromkeys(ir.SYMBOLS, bars),
                            _replay=lambda *_: (None, None, dict(IEF={}), None),
                            _read_evidence=lambda *_: ("issuer", "issuer", ledgers)):
            args = Path("."), "reference", "pair", "dividends", "issuer"
            result = ir.investigate(*args)
            with localcontext() as ctx:
                ctx.prec = 5
                self.assertEqual(ir.investigate(*args), result)
            self.assertEqual(result["status"], "DIAGNOSTIC_ONLY")
            self.assertFalse(result["research_authorized"] or result["corrections_applied"])
            self.assertEqual(result["proposal_sha256"], digest(json_bytes(result["proposal"])))
            action["issuer_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed"):
                ir.investigate(*args)
