"""Price sensitivity is an additional qualification gate, never study approval."""

import copy
import math
import unittest
from decimal import Context, Inexact, localcontext
from fractions import Fraction

from quantlab.codec import json_bytes
from quantlab.research_policy import assess, reference_panel


DAYS = ("2024-01-02", "2024-01-03", "2024-01-04")


def prices(values):
    return [{"date": d, "close": str(v)} for d, v in zip(DAYS, values)]


def inputs(candidate, reference):
    rows = prices(candidate)
    for i, row in enumerate(rows):
        close = Fraction(row["close"])
        prior = Fraction(rows[i - 1]["close"])
        row.update(adjusted_close=row["close"], cash="0" if i else None, split="1" if i else None,
                   total_return=format(close / prior - 1, ".50g") if i else None,
                   total_index=format(close / Fraction(rows[0]["close"]), ".50g"))
    return {"SPY": rows}, {"SPY": prices(reference)}


def check(panel, other, mode="buy_and_hold"):
    return assess(panel, other, profile=mode, blockers=[], warnings=[])


class QualificationTests(unittest.TestCase):
    def test_predeclared_profiles_and_strict_raw_boundary(self):
        panel, ref = inputs(["100.01", "101.0101", "105.0105"], [100, 101, 105])
        report = check(panel, ref)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["policy"]["version"], 1)
        self.assertTrue(report["warnings"])
        detail = report["sensitivity"]["SPY"]
        self.assertEqual(detail["raw"]["different"], 3)
        self.assertEqual(detail["raw"]["worst"]["gap_bp"], "1")
        self.assertEqual(detail["raw"]["examples"][0]["candidate"], "100.01")
        self.assertEqual(detail["economic"]["worst_daily"]["gap_bp"], "0")
        self.assertEqual(check(panel, ref, "periodic")["status"], "BLOCKED")
        panel, ref = inputs(["100.010000000000000000000000000001", "101.0101"], [100, 101])
        self.assertTrue(check(panel, ref)["sensitivity"]["SPY"]["raw"]["worst"]["exceeded"])
        with self.assertRaises(ValueError):
            check(panel, ref, "in_sample")

    def test_actions_reinvest_at_each_close_and_verify_reference(self):
        panel, ref = inputs([50, 100, 102], [50, 99, 102])
        panel["SPY"][1].update(cash="1", split="0.5", total_return="0.01", total_index="1.01")
        panel["SPY"][2].update(total_index="1.0302")
        ref["SPY"][1]["adjusted_close"] = "999"
        snapshot = copy.deepcopy((panel, ref))
        alt = reference_panel(panel, ref)["SPY"]
        self.assertEqual(alt[1]["total_index"], "1")
        self.assertEqual(alt[1]["adjusted_close"], "999")
        self.assertAlmostEqual(float(alt[2]["total_index"]), 102 / 99)
        report = check(panel, ref)
        self.assertEqual(report["status"], "BLOCKED")
        expected = (1.0302 - 102 / 99) * 10000
        terminal = report["sensitivity"]["SPY"]["economic"]["terminal"]
        self.assertAlmostEqual(float(terminal["gap_bp"]), expected)
        self.assertEqual(snapshot, (panel, ref))

    def test_interior_reversal_hidden_at_endpoints(self):
        report = check(*inputs([100, 80, 100], [100, 100, 100]))
        self.assertEqual(report["status"], "BLOCKED")
        economic = report["sensitivity"]["SPY"]["economic"]
        self.assertEqual(economic["terminal"]["gap_bp"], "0")
        self.assertEqual(economic["max_drawdown"]["gap_bp"], "2000")
        self.assertEqual(economic["worst_daily"]["gap_bp"], "2500")
        self.assertEqual(economic["worst_path"]["date"], DAYS[1])
        self.assertAlmostEqual(float(economic["annualized_volatility"]["gap_bp"]), 4500 * math.sqrt(126))

    def test_sensitivity_can_block_even_if_every_close_is_in_bounds(self):
        report = check(*inputs(["99.992", "100.008", "99.992"], [100, 100, 100]))
        s = report["sensitivity"]["SPY"]
        self.assertFalse(s["raw"]["worst"]["exceeded"])
        self.assertTrue(s["economic"]["worst_daily"]["exceeded"])
        self.assertTrue(s["economic"]["annualized_volatility"]["exceeded"])
        self.assertEqual(report["status"], "BLOCKED")

    def test_tiny_opposite_moves_are_visible_and_replayable(self):
        panel, ref = inputs([100, "100.00001", 100], [100, "99.99999", 100])
        baseline = check(panel, ref)
        self.assertEqual(baseline["status"], "PASS")
        self.assertEqual(baseline["sensitivity"]["SPY"]["direction_conflicts"], list(DAYS[1:]))
        with localcontext(Context(prec=2, traps=[Inexact])):
            self.assertEqual(json_bytes(check(panel, ref)), json_bytes(baseline))

    def test_upstream_blockers_survive_identical_prices(self):
        panel, ref = inputs([100, 101], ["100.00", 101])
        incoming = ["No independent action evidence"]
        report = assess(panel, ref, profile="periodic", blockers=incoming, warnings=["Check source"])
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["blockers"], incoming)
        self.assertIn("Check source", report["warnings"])
        self.assertIsNone(report["sensitivity"]["SPY"]["economic"]["annualized_volatility"])
        self.assertEqual(report["sensitivity"]["SPY"]["raw"]["different"], 0)

    def test_invalid_or_missing_evidence_never_contributes_economic_comparison(self):
        for source, key, value in [
            (0, "cash", None), (0, "total_return", "0.9"), (0, "split", "0"), (0, "total_index", "7"),
            (1, "date", DAYS[0]), (1, "close", "0"), (1, "close", True), (1, "close", "NaN"),
        ]:
            with self.subTest(source=source, key=key):
                pair = inputs([100, 101, 102], [100, 101, 102])
                pair[source]["SPY"][1][key] = value
                report = check(*pair)
                self.assertEqual(report["status"], "BLOCKED")
                self.assertIsNone(report["sensitivity"]["SPY"]["economic"])
                if source == 0:
                    self.assertEqual(report["sensitivity"]["SPY"]["raw"]["compared"], 3)
                with self.assertRaises(ValueError):
                    reference_panel(*pair)

    def test_empty_missing_and_joint_session_gaps(self):
        self.assertEqual(check({}, {})["status"], "BLOCKED")
        panel, ref = inputs([100, 101, 102], [100, 101, 102])
        self.assertEqual(check(panel, {})["status"], "BLOCKED")
        del ref["SPY"][1]
        self.assertEqual(check(panel, ref)["status"], "BLOCKED")
        del panel["SPY"][1]
        panel["SPY"][1]["total_return"] = "0.02"
        self.assertEqual(check(panel, ref)["status"], "BLOCKED")

    def test_copied_symbol_or_different_scope(self):
        panel, ref = inputs([100, 101, 102], [100, 101, 102])
        other, prices2 = inputs([111, 112], [111, 112])
        panel["IEF"], ref["IEF"] = other["SPY"], prices2["SPY"]
        self.assertEqual(check(panel, ref)["status"], "BLOCKED")
        with self.assertRaises(ValueError):
            reference_panel(panel, ref)
        panel["IEF"], ref["IEF"] = copy.deepcopy(panel["SPY"]), copy.deepcopy(ref["SPY"])
        report = check(panel, ref)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("repeated reference" in reason for reason in report["blockers"]))

    def test_missing_reference_day_keeps_shared_price_findings_without_bridging(self):
        panel, other = inputs([100, 101, 102], [100, 101, 103])
        del other["SPY"][1]
        report = check(panel, other)
        self.assertEqual(report["status"], "BLOCKED")
        result = report["sensitivity"]["SPY"]
        self.assertIsNone(result["economic"])
        self.assertEqual(result["raw"]["candidate_only"], [DAYS[1]])
        self.assertEqual(result["raw"]["compared"], 2)
        self.assertEqual(result["raw"]["different"], 1)
        self.assertEqual(result["raw"]["worst"]["date"], DAYS[2])
