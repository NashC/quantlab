"""Dated investigations are derived from replayed, invented deliveries only."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.action_resolution import markdown, resolve
from quantlab.action_review import review
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history_inventory import stage
from test_history_inventory import HEADER
from test_history_qualification import DAYS, END, independent

FIRST, DAY = DAYS


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.source = self.base / "delivery"
        self.source.mkdir()
        self.events = independent(self.base / "events")
        self.record = self.events / "evidence.json"
        self.original = json.loads(self.record.read_bytes())

    def create(self, reported="1", actual="1", raw=("100", "99"), adj=("100", "99"),
               split=None, uncovered=False, previous=None):
        ledger = self.original["funds"]["IEF"]
        ledger["dividends"]["rows"] = [dict(date=DAY, amount=actual)] if actual else []
        ledger["splits"]["rows"] = [dict(date=DAY, ratio=split)] if split else []
        if uncovered:
            ledger = {"dividends": ledger["dividends"]}
        self.record.write_bytes(json_bytes(dict(schema=1, funds={"IEF": ledger})))
        rows = [f"{FIRST},{DAY},1,1,1,0\n"]
        if reported:
            rows.append(f"{DAY},{DAY},{reported},{reported},1,0\n")
        (self.source / "IEF_dividends.csv").write_text(HEADER + "".join(rows))
        for mode, closes in (("adj", adj), ("raw", raw)):
            if closes is None:
                continue
            stem = f"IEF_day_{mode}_{FIRST}_{DAY}"
            with ZipFile(self.source / f"{stem}.zip", "w") as archive:
                archive.writestr(stem + ".csv", "date,open,high,low,close,volume\n" + "".join(
                    f"{day},{p},{p},{p},{p},20\n" for day, p in zip(DAYS, closes, strict=True)))
        key, _ = stage(self.home, self.source, END)
        return review(self.home, kind="inventory", key=key, evidence=self.events,
                      record=True, previous=previous, symbol="IEF")["review_sha256"]

    def test_history_retains_reopening_and_loss_of_coverage_and_checks_every_ancestor(self):
        first = self.create()
        second = self.create(adj=("99", "99"), previous=first)
        third = self.create(previous=second)
        fourth = self.create(adj=("99", "99"), uncovered=True, previous=third)
        clean = resolve(self.home, second)
        self.assertEqual(clean["resolved"], [DAY])
        self.assertEqual(clean["outstanding"], [])
        result = resolve(self.home, fourth)
        self.assertEqual(result["outstanding"], [DAY])
        self.assertFalse(result["research_authorized"])
        timeline = result["cases"][DAY]
        self.assertEqual([entry["status"] for entry in timeline], ["OPEN", "RESOLVED", "REOPENED", "UNVERIFIED"])
        self.assertEqual(timeline[0]["impact"]["classification"], "price_only")
        self.assertEqual(timeline[0]["impact"]["adjusted_minus_economic_bp"], "-100")
        self.assertEqual(timeline[1]["impact"]["classification"], "multiple_fits")
        self.assertEqual(timeline[-1]["impact"]["assumption"], "no_simultaneous_split")
        self.assertIn("(conditional)", markdown(result))
        (self.home / "history" / "action-reviews" / first).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            resolve(self.home, fourth)

    def test_backward_fit_is_diagnostic_and_never_changes_flags(self):
        key = self.create("10", "10", raw=("100", "81"), adj=("90", "81"))
        report = resolve(self.home, key)
        row = report["cases"][DAY][0]
        self.assertEqual(report["open_by_reason"], {"return_gap": 1})
        self.assertEqual(row["impact"]["classification"], "backward")
        self.assertEqual(row["impact"]["adjusted_minus_economic_bp"], "-100")
        self.assertEqual(row["impact"]["backward_factor_gap_bp"], "0")
        self.assertEqual(report["status"], "FOLLOW_UP")

    def test_vanished_action_retains_clean_baseline_despite_zero_return_gap(self):
        first = self.create(adj=("99", "99"))
        key = self.create(None, None, previous=first)
        result = resolve(self.home, key)
        before, after = result["cases"][DAY]
        self.assertEqual(before["status"], "MATCHED")
        self.assertEqual(before["cash"]["independent"], "1")
        self.assertEqual(after["cash"]["classification"], "disappeared")
        self.assertEqual(after["impact"]["adjusted_minus_economic_bp"], "0")
        self.assertEqual(result["outstanding"], [DAY])

    def test_rounding_boundary_and_cash_impact_use_post_split_units(self):
        for actual, difference, label in (("2.005", "-0.005", "compatible_with_rounding"),
                                          ("2.0050000000001", "-0.0050000000001", "different")):
            key = self.create("2.00", actual, raw=("100", "198"), adj=("100", "100"), split="0.5")
            row = resolve(self.home, key)["cases"][DAY][0]
            self.assertEqual(row["cash"]["classification"], label)
            self.assertEqual(row["cash"]["difference_usd"], difference)
            self.assertAlmostEqual(float(row["impact"]["cash_difference_bp"]), 50 * float(difference))
            self.assertEqual(row["reasons"], ["cash_amount_difference", "dividend_mismatch"])

    def test_one_sided_amounts_are_sensitivities_and_not_imputed_zeroes(self):
        for a, b, label in ((None, "1", "independent_only"), ("1", None, "provider_only")):
            report = resolve(self.home, self.create(a, b))
            row = report["cases"][DAY][0]
            self.assertEqual(row["cash"]["classification"], label)
            self.assertIsNone(row["cash"]["difference_usd"])
            self.assertIsNone(row["impact"]["cash_difference_bp"])
            self.assertEqual(row["impact"]["one_sided_cash_bp"], "100")

    def test_missing_close_preserves_cash_only_gap_and_cli_is_read_only(self):
        key = self.create("1.20", "1.18", raw=None, adj=None)

        def inventory():
            return {p: digest(p.read_bytes()) for p in self.home.rglob("*") if p.is_file()}

        def cli(*args):
            with patch.dict("os.environ", QL_HOME=str(self.home)), redirect_stdout(StringIO()) as stream, \
                    patch("sys.argv", ["quantlab", "action-resolution", key, *args]):
                main()
            return stream.getvalue()

        before = inventory()
        report = json.loads(cli())
        self.assertEqual(report["unmeasured_dates"], [DAY])
        row = report["cases"][DAY][0]
        self.assertIsNone(row["impact"])
        self.assertEqual(row["cash"]["difference_usd"], "0.02")
        self.assertIn("No price observations", cli("--format", "markdown"))
        self.assertEqual(before, inventory())

    def test_empty_queue_preserves_interval_issues(self):
        key = self.create(None, None, uncovered=True)
        report = resolve(self.home, key)
        self.assertEqual(report["outstanding"], [])
        self.assertEqual(report["status"], "FOLLOW_UP")
        self.assertIn("Missing independent splits", markdown(report))

    def test_two_clean_feeds_changing_together_still_report_revision(self):
        first = self.create(adj=("99", "99"))
        second = self.create("2", "2", raw=("200", "198"), adj=("198", "198"), previous=first)
        same = self.create("2.0", "2.00", raw=("200", "198"), adj=("198", "198"), previous=second)
        result = resolve(self.home, same)
        self.assertEqual(result["outstanding"], [])
        self.assertEqual(len(result["revisions"]), 1)
        change = result["revisions"][0]
        self.assertEqual(change["previous_review"], first)
        self.assertEqual(change["review"], second)
        self.assertEqual(change["independent_terms_effect_bp"], "50")
        self.assertEqual(set(change["changes"]), {"independent_cash", "reported_cash"})
        self.assertEqual([r["review_sha256"] for r in result["cases"][DAY]], [first, second, same])
        self.assertIn("independent cash 1 → 2", markdown(result))

    def test_conditional_revision_effect_is_unavailable(self):
        first = self.create(adj=("99", "99"))
        second = self.create("2", "2", raw=("100", "98"), adj=("98", "98"), previous=first, uncovered=True)
        report = resolve(self.home, second)
        self.assertIsNone(report["revisions"][0]["independent_terms_effect_bp"])
        self.assertIn(DAY, report["outstanding"])

    def test_display_does_not_round_a_breach_to_one_basis_point(self):
        from fractions import Fraction
        key = self.create(raw=("100", "99"), adj=("100", "100.010000000000000001"))
        impact = resolve(self.home, key)["cases"][DAY][0]["impact"]
        self.assertGreater(Fraction(impact["adjusted_minus_economic_bp"]), 1)
        self.assertEqual(impact["classification"], "unexplained")
