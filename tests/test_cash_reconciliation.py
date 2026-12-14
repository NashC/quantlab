"""Independent scenarios over synthetic cash records and paired quotes."""

import unittest
from datetime import date
from decimal import localcontext
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from quantlab import cash_reconciliation as cr
from quantlab.codec import digest, json_bytes


class CashReconciliationTests(unittest.TestCase):
    days = ["2007-08-31", "2007-09-04", "2007-09-05"]
    before, ex, last = days

    def setUp(self):
        self.prices = {
            s: [dict(date=d, close=str(100 + i), adjusted_close=str(99 + i + (d == self.last))) for d in self.days]
            for i, s in enumerate(cr.SYMBOLS)}
        self.reference = dict(issuer_split_gaps=[], payment_issues=[], flags=[], events={
            d: dict(status="BOUNDED", compatible=dict(issuer=True), zero_cash_compatible=False)
            for d in self.days[1:]})
        self.source = {self.ex: "2", self.last: "1.000001"}
        self.staged = {self.last: "1.0000"}

    def fund(self):
        return cr._fund("IEF", self.days, [dict(date=d, close="50") for d in self.days], self.prices["BIL"],
                        self.source, self.staged, {}, self.reference, cr.protocol()["weights"])

    def test_separate_missing_payment_from_rounding_and_do_not_apply(self):
        findings, fund = self.fund()
        (impact, missing), (tiny, amount) = findings
        self.assertEqual(impact, F(2, 50))
        self.assertEqual(tiny, F(1, 50_000_000))
        self.assertEqual(missing["classification"], "omission_supported")
        self.assertIsNone(missing["cash"]["reported"])
        self.assertIsNone(missing["cash"]["difference_usd"])
        self.assertEqual(missing["affected_portfolios"], ["candidate"])
        self.assertEqual(missing["feeds"]["marilux"]["issuer_minus_staged_bp"], "200")
        self.assertEqual(amount["classification"], "rounding_both_fit")
        self.assertEqual(amount["cash"]["reported"], "1.0000")
        proposal = fund["scenario"]
        self.assertEqual(proposal["status"], "PROPOSED_ONLY")
        self.assertEqual(proposal["original_ledger_sha256"], digest(json_bytes({self.last: "1"})))
        self.assertEqual(proposal["overlay_ledger_sha256"], digest(json_bytes(self.source)))
        self.assertEqual(self.staged, {self.last: "1.0000"})

    def test_false_positive_omissions_and_broken_quotes(self):
        self.reference["events"][self.ex]["zero_cash_compatible"] = True
        self.assertEqual(self.fund()[0][0][1]["classification"], "missing_unresolved")
        self.reference["events"][self.ex] = dict(status="INCONSISTENT_ADJACENT_BLOCK")
        self.assertEqual(self.fund()[0][0][1]["classification"], "missing_unresolved")
        self.prices["BIL"][0]["adjusted_close"] = "98"
        rows, fund = self.fund()
        self.assertFalse(fund["staged_path_fits"])
        self.assertEqual(rows[1][1]["classification"], "adjustment_unresolved")

    def test_matching_cash_does_not_mask_broken_price_models(self):
        self.staged = self.source.copy()
        self.reference["events"][self.last]["compatible"]["issuer"] = False
        self.reference["events"][self.ex] = dict(status="INCONSISTENT_ADJACENT_BLOCK")
        rows, fund = self.fund()
        self.assertFalse(rows)
        self.assertFalse(fund["staged_path_fits"])
        self.assertTrue(fund["review_issues"])
        self.assertEqual(fund["adjustment_check"]["first_outside"], self.before)
        self.assertEqual(fund["reference_issuer_excluded"], [self.last])
        self.assertEqual(fund["reference_unbounded"], [self.ex])

    def test_print_precision_does_not_certify_adjustment_or_allow_large_difference(self):
        self.source[self.last] = "1.001"
        self.staged[self.last] = "1.00"
        self.assertEqual(self.fund()[0][1][1]["classification"], "rounding_staged_only")
        self.staged[self.last] = "1.000"
        self.assertEqual(self.fund()[0][1][1]["classification"], "amount_conflict")
        self.staged[self.before] = "2"
        self.assertEqual(len(self.fund()[0]), 2)
        self.staged["2007-09-01"] = "3"
        with self.assertRaisesRegex(ValueError, "extra dates"):
            self.fund()

    def test_reverse_split_cash_and_discount_methodology(self):
        effect, factor, feed = cr._returns(F(100), F(199), F(1, 2), F(2), F(0))
        self.assertEqual(effect, F(1, 100))
        self.assertEqual(factor, F(201, 199))
        self.assertTrue(feed["direction_changed"])
        self.assertEqual(feed["issuer_return_bp"], "50")
        self.assertEqual(feed["staged_scenario_return_bp"], "-50")
        self.assertAlmostEqual(float(feed["issuer_backward_minus_economic_bp"]), 10000 * (199/198 - 201/200))
        value = cr._terminal(dict(zip(self.days, [F(100), F(199), F(199)])), {self.ex: F(2)}, {self.ex: F(1, 2)})
        self.assertEqual(value, F(201, 200))

    def test_compounded_amount_spread_preserves_opposite_errors(self):
        self.source = {self.ex: "2", self.last: "1"}
        self.staged = {self.ex: "1", self.last: "2"}
        summary = self.fund()[1]["impacts"]["marilux"]
        self.assertEqual(F(summary["terminal_relative_bp"]), 0)
        self.assertEqual(F(summary["amounts_only_relative_bp"]), 0)
        self.assertAlmostEqual(float(summary["amounts_only_spread_bp"]), 10000 * ((102 / 101)**2 - 1))
        with patch.object(cr, "_terminal", return_value=F(1)):
            self.source[self.last] = "2"
            with self.assertRaisesRegex(ValueError, "reinvested holdings"):
                self.fund()

    def test_reconciliation_pins_inputs_orders_impacts_and_rejects_mutation(self):
        panels = {s: dict(bars=bars, splits=[]) for s, bars in self.prices.items()}
        files = {}
        ledger = SimpleNamespace(rows=self.source, sha256="doc", documents=())
        actions = dict(issuer_sha256="issuer", start=date.fromisoformat(cr.FIRST),
                       through=date.fromisoformat(cr.LAST), split_basis="conditional", capture_issues=[],
                       funds=dict.fromkeys(cr.SYMBOLS, self.reference))
        manifest = dict(through=cr.LAST, normalized_sha256="panels")
        heads = {("reference", "IEF"): "head"}
        entry = dict(kind="cash", date=self.ex, status="OPEN", before="2", after="2")
        with patch.multiple(cr, treasury_actions=lambda *_: actions,
                            _blob=lambda _, key: json_bytes(panels if key == "panels" else manifest),
                            _window=lambda *_: (None, self.days),
                            _pair=lambda *_: self.prices,
                            _replay=lambda *_: (files, None, dict.fromkeys(cr.SYMBOLS, self.staged), None),
                            _read_evidence=lambda *_: ("issuer", "issuer",
                                                       {s: dict(dividends=ledger) for s in cr.SYMBOLS})), \
                patch.object(cr.action_corrections, "tips", return_value=heads) as tips, \
                patch.object(cr.action_corrections, "replay", return_value=dict(entries=[entry])):
            args = Path("."), "reference", "pair", "dividends", Path("issuer")
            result = cr.investigate(*args)
            with localcontext() as ctx:
                ctx.prec = 3
                self.assertEqual(cr.investigate(*args), result)
            self.assertEqual(result["status"], "REVIEW")
            self.assertFalse(result["research_authorized"] or result["study_authorized"] or result["corrections_applied"])
            self.assertEqual(result["counts"], dict(omission_supported=3, rounding_both_fit=3))
            impacts = [F(row["absolute_impact_bp"]) for row in result["findings"]]
            self.assertEqual(impacts, sorted(impacts, reverse=True))
            self.assertEqual(result["funds"]["IEF"]["reference_decisions"], [entry])
            self.assertEqual(result["funds"]["SPY"]["reference_decisions"], [])
            heads.clear()
            self.assertNotEqual(cr.investigate(*args)["proposal_sha256"], result["proposal_sha256"])
            files["IEF_dividends.csv"] = b"same"
            ledger.documents = (digest(b"same"),)
            with self.assertRaisesRegex(ValueError, "reused"):
                cr.investigate(*args)
            files.clear()
            tips.side_effect = [{}, {("reference", "IEF"): "new"}]
            with self.assertRaisesRegex(ValueError, "history changed"):
                cr.investigate(*args)
            self.prices["IEF"] = self.prices["SPY"]
            with self.assertRaisesRegex(ValueError, "Repeated"):
                cr.investigate(*args)
            actions["issuer_sha256"] = "other"
            with self.assertRaisesRegex(ValueError, "Issuer evidence"):
                cr.investigate(*args)
