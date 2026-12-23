import json
from unittest import TestCase
from unittest.mock import patch

from quantlab.stock_opening_roster import report


class OpeningRosterTests(TestCase):
    def test_unknown_population_and_no_backfilling(self):
        before = report("2023-01-03")
        self.assertEqual(before["opening"]["counts"]["additions"], 0)
        self.assertNotIn("GEHC", json.dumps(before))
        opening = report("2024-01-02")
        self.assertEqual(opening["opening"]["as_of"], "2023-12-29")
        self.assertEqual(opening["counts"], dict(additions=15, removals=15, notices=11,
                         quarterly_notices=4, off_cycle_notices=7,
                         removals_without_observed_addition=15))
        self.assertIsNone(opening["roster"])
        self.assertIsNone(opening["missing_constituent_count"])
        self.assertTrue(opening["missing_starting_population"])
        self.assertFalse(opening["complete"] or opening["eligible_for_backtest"]
                         or opening["research_authorized"])
        later = report("2025-12-31")
        self.assertEqual(opening["opening"], later["opening"])
        self.assertEqual(later["counts"]["additions"], 50)
        self.assertEqual(later["counts"]["removals"], 50)
        self.assertEqual(later["gaps"]["unverified_quarters"], ["2025-06-23"])
        self.assertEqual(later["opening"]["gaps"]["unverified_quarters"], [])

    def test_known_announcement_does_not_advance_effective_removal(self):
        early = report("2024-09-30")
        self.assertEqual(early["confirmed_additions"][-1]["symbol"], "AMTM")
        self.assertNotIn("BBWI", [row["symbol"] for row in early["confirmed_removals"]])
        later = report("2024-12-23")
        self.assertIn("BBWI", later["removals_without_observed_addition"])
        self.assertNotIn("AMTM", later["removals_without_observed_addition"])
        self.assertIn("AMTM", [row["symbol"] for row in later["confirmed_removals"]])

    def test_late_disclosure_not_visible_at_prior_close_or_weekend(self):
        event = dict(symbol="EXAMPLE", announced="2023-12-29", effective="2023-12-28",
                     source="https://press.spglobal.com/2023-12-29-Example", kind="off_cycle", added=True)
        with patch("quantlab.stock_membership_events._changes", return_value=[event]):
            for day in ("2023-12-29", "2023-12-31", "2024-01-01"):
                self.assertEqual(report(day)["confirmed_additions"], [])
            current = report("2024-01-02")
            self.assertEqual(current["confirmed_additions"], [dict(event, available="2024-01-02")])
            self.assertEqual(current["opening"]["confirmed_additions"], [])

    def test_retroactive_entry_cannot_cover_earlier_exit(self):
        entry=dict(symbol="A",announced="2024-01-05",effective="2024-01-02",added=True,
                   source="https://press.spglobal.com/2024-01-05-A",kind="off_cycle")
        removal=dict(entry,added=False,effective="2024-01-04",announced="2024-01-03",
                     source="https://press.spglobal.com/2024-01-03-A")
        with patch("quantlab.stock_membership_events._changes",return_value=[entry,removal]):
            self.assertEqual(report("2024-01-09")["removals_without_observed_addition"],["A"])

    def test_invalid_dates_and_conflicting_changes(self):
        for day in ("2024-02-30", "20240101", "2026-01-01", None):
            with self.assertRaises(ValueError):
                report(day)
        event = report("2023-01-04")["confirmed_additions"][0]
        with patch("quantlab.stock_membership_events._changes", return_value=[event, dict(event, added=False)]):
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                report("2023-01-04")
