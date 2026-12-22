"""Proposed evidence grades preserve the existing gate and require a fresh replay."""

import unittest
from fractions import Fraction
from itertools import product

import test_pilot_refresh as fixtures
from quantlab import research_dataset, research_grades as grades, research_policy
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.research_actions import decimal_text
from test_history_qualification import DAYS, END, paired


class ReplayTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.RefreshTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.home = fixture.home
        self.events = fixture.pilot.issuer
        self.inputs = dict(snapshot=fixture.delivery(), references=[fixture.secondary],
                           symbols=["SPY", "BIL", "IEF"], start=DAYS[0], through=DAYS[-1], profile="buy_and_hold")

    def check(self, **changes):
        return grades.assess(self.home, self.events, **(self.inputs | changes))

    def test_strict_pass_is_pinned_and_grants_no_authority(self):
        result = self.check()
        self.assertEqual(result["grade"], "A")
        self.assertEqual(result["blockers"], [])
        expected = research_dataset.assemble(self.home, self.events, **self.inputs)[0]
        self.assertEqual(result["qualification_sha256"], digest(json_bytes(expected)))
        self.assertFalse(result["research_authorized"] or result["production_authorized"])
        with self.assertRaisesRegex(ValueError, "Treasury scope"):
            self.check(treasury=True)
        (self.home / "history" / "snapshots" / self.inputs["snapshot"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()

    def test_missing_primary_fund_quarantines_joint_panel(self):
        snapshot = capture(self.home, "Marilux", [paired(self.home / "other", ("BIL", "SPY"))], END)[0]
        result = self.check(snapshot=snapshot)
        self.assertEqual(result["grade"], "D")
        self.assertEqual(result["funds"]["IEF"]["grade"], "D")
        self.assertEqual(result["funds"]["BIL"]["grade"], "C")
        self.assertIn("retrieval receipts", str(result["blockers"]))

    def test_single_symbol_retains_cross_ticker_identity_blocks(self):
        report, values, _ = research_dataset.assemble(self.home, self.events, **self.inputs)
        warning = "Repeated raw close history across SPY, QQQ"
        report["funds"]["SPY"]["blockers"].append(warning)
        report.update(status="BLOCKED", blockers=["SPY · " + warning])
        result = grades._triage(report, values, False)
        self.assertEqual(result["funds"]["SPY"]["grade"], "D")
        self.assertEqual(result["funds"]["SPY"]["identity_blockers"], [warning])

    def test_missing_receipts_keep_intact_raw_at_c(self):
        snapshot = capture(self.home, "Marilux", [paired(self.home / "other", self.inputs["symbols"])], END)[0]
        result = self.check(snapshot=snapshot)
        self.assertEqual(result["grade"], "C")
        self.assertIn("retrieval receipts", str(result["blockers"]))


class ProposedGradesTests(unittest.TestCase):
    def compare(self, middle="101.1", end="102", *, blockers=(), profile="buy_and_hold"):
        days = [*DAYS, "2007-06-01"]
        panel = [dict(date=days[0], close="100", cash=None, split=None, total_return=None, total_index="1")]
        previous = Fraction(100)
        for day, price in zip(days[1:], [101, 102]):
            panel.append(dict(date=day, close=str(price), cash="0", split="1",
                              total_return=decimal_text(price / previous - 1),
                              total_index=decimal_text(Fraction(price, 100))))
            previous = Fraction(price)
        ref = [dict(date=d, close=p) for d, p in zip(days, ("100", middle, end))]
        values = dict(panel={"SPY": panel}, reference={"SPY": ref})
        report = research_policy.assess(**values, profile=profile, blockers=blockers, warnings=[])
        report["inputs"] = dict(symbols=["SPY"], start=days[0], through=days[-1], profile=profile)
        return grades._triage(report, values, False)

    def test_transient_change_keeps_strict_failure(self):
        result = self.compare()
        self.assertEqual(result["grade"], "B")
        self.assertEqual(result["strict_status"], "BLOCKED")
        self.assertEqual([e["message"] for e in result["grade_b_exceptions"]], result["strict_blockers"])
        self.assertFalse(result["study_authorized"])
        self.assertIn("SPY: raw close gap exceeds policy", result["strict_blockers"])
        self.assertEqual(result["funds"]["SPY"]["bounds"]["drawdown_change_bound_bp"], "0.000000")
        self.assertFalse(result["research_authorized"])
        self.assertEqual(self.compare(profile="periodic")["grade"], "C")

    def test_unrelated_blockers_and_duplicate_messages_are_preserved(self):
        for blocker in ("missing receipt", "cash omission", "SPY: raw close gap exceeds policy"):
            result = self.compare(blockers=[blocker])
            self.assertEqual(result["grade"], "C")
            self.assertEqual(result["blockers"], [blocker])

    def test_limits_and_raw_screen(self):
        self.assertEqual(self.compare("102.01", "104")["grade"], "C")
        self.assertEqual(self.compare("99.9")["grade"], "C")
        self.assertEqual(self.compare(end="102.02")["grade"], "C")
        self.assertEqual(self.compare(end="102.01")["grade"], "B")
        self.assertEqual(grades.exploratory_grade(complete_raw=True, integrity_ok=False), "D")
        with self.assertRaises(ValueError):
            grades.exploratory_grade(complete_raw="no")


class BoundsTests(unittest.TestCase):
    def test_envelope_contains_every_cash_split_and_price_path(self):
        paths = {"A": ({0: 100, 1: 57, 2: 45}, {0: 102, 1: 55, 2: 46}, {1: 2}, {1: 2}),
                 "B": ({0: 83, 1: 78, 2: 76}, {0: 82, 1: 80, 2: 85}, {2: 1}, {})}
        weights = dict(A=Fraction(3, 5), B=Fraction(2, 5))
        marks, losses = [], []
        for bits in product(range(2), repeat=6):
            wealth = [Fraction(10015, 10000), Fraction(1), Fraction(0), Fraction(0)]
            for offset, (symbol, (a, b, cash, splits)) in enumerate(paths.items()):
                quotes = [(a, b)[bits[offset * 3 + k]][k] for k in range(3)]
                value = weights[symbol]
                for k in (1, 2):
                    value *= Fraction(splits.get(k, 1) * (quotes[k] + cash.get(k, 0)), quotes[k - 1])
                    wealth[k + 1] += value
            marks.append(wealth)
            losses.append(max(1 - w / max(wealth[:k + 1]) for k, w in enumerate(wealth)))
        bounds = grades.hold_bounds(paths, weights, fee_bp=15)
        spreads = [max(m) / min(m) - 1 for m in zip(*marks)]
        for key, value in (("terminal_relative_bp", spreads[-1]), ("peak_relative_bp", max(spreads)),
                           ("drawdown_change_bound_bp", max(losses) - min(losses))):
            self.assertGreaterEqual(Fraction(bounds[key]), 10000 * value)
            self.assertLess(Fraction(bounds[key]), 2000)

    def test_alternate_cash_cannot_net_away_opposite_differences(self):
        quotes = {0: 100, 1: 100, 2: 100}
        path = {"IEF": (quotes, quotes, {1: 1, 2: 2}, {})}
        bounds = grades.hold_bounds(path, {"IEF": 1}, alternate_cash={"IEF": {1: 2, 2: 1}})
        # Constant ledger choices have identical ending levels. Mixing the
        # larger payments yields 1.02 squared versus 1.01 squared.
        exact = (Fraction(102, 101)**2 - 1) * 10000
        self.assertLessEqual(exact, Fraction(bounds["terminal_relative_bp"]))
        self.assertLess(Fraction(bounds["terminal_relative_bp"]) - exact, Fraction(1, 10**6))
        for bad in ({"IEF": {1: 2}}, {"IEF": {1: 0, 2: 2}}, {"SPY": {}}):
            with self.assertRaises(ValueError):
                grades.hold_bounds(path, {"IEF": 1}, alternate_cash=bad)

    def test_reject_bad_scope_prices_or_terms(self):
        left = {1: 100, 2: 101}
        for path in ((left, {1: 3}, {}, {}), (left, left, {1: 2}, {}),
                     (left, left, {}, {2: 0}), (left, left, {2: -1}, {})):
            with self.assertRaises(ValueError):
                grades.hold_bounds({"SPY": path}, {"SPY": 1})
        for weight in (False, 1.0, "0.9", 2):
            with self.assertRaises(ValueError):
                grades.hold_bounds({"SPY": (left, left, {}, {})}, {"SPY": weight})
