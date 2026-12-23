import json
from unittest import TestCase
from unittest.mock import patch

from quantlab import stock_historical_exits as exits


class HistoricalExitsTests(TestCase):
    def test_full_inventory_retains_gaps(self):
        result = exits.report("2025-12-31")
        self.assertEqual(result["summary"], dict(entries=50, removals=50, filings=11,
                         matched_removals=11, unclassified_removals=39, verified_settlements=0))
        self.assertIsNone(result["roster"])
        self.assertFalse(result["complete"])
        self.assertFalse(result["eligible_for_backtest"])
        self.assertEqual(result["gaps"]["unverified_quarters"], ["2025-06-23"])
        self.assertEqual(result["gaps"]["opening_roster"], "unknown")
        for row in result["exit_evidence"]:
            self.assertLess(row["accepted_et"][:10], row["available"])
            self.assertIsNone(row["settlement"])
            self.assertFalse(row["bookable"])
        self.assertFalse(any(row["bookable"] for row in result["removals"]))

    def test_non_session_disclosure_waits_for_next_open(self):
        from unittest.mock import patch
        key=("ATVI","2023-10-18")
        event=exits._EXITS[key]._replace(accepted="2023-10-14 14:00:00")
        with patch.dict(exits._EXITS,{key:event}):
            self.assertFalse(exits.report("2023-10-15",symbol="ATVI")["exit_evidence"])
            self.assertEqual(exits.report("2023-10-16",symbol="ATVI")["exit_evidence"][0]["available"],
                             "2023-10-16")

    def test_merger_can_precede_removal_without_revealing_it(self):
        self.assertNotIn("95.00", json.dumps(exits.report("2023-10-15", symbol="ATVI")))
        early = exits.report("2023-10-16", symbol="ATVI")
        self.assertEqual(early["removals"], [])
        self.assertNotIn("2023-10-18", json.dumps(early))
        cash = early["exit_evidence"][0]
        self.assertEqual(cash["cash_usd"], "95.00")
        self.assertEqual(cash["listing_evidence"], "requested")
        self.assertIsNone(cash["suspension_before_open"])
        late = exits.report("2023-10-18", symbol="ATVI")
        self.assertEqual(late["removals"][0]["merger_filing"], cash["filing"])

    def test_terms_can_lag_removal_and_contingent_is_not_cash(self):
        early = exits.report("2025-08-28", symbol="WBA")
        self.assertEqual(early["removals"][0]["exit_status"], "unknown")
        self.assertEqual(early["exit_evidence"], [])
        terms = exits.report("2025-08-29", symbol="WBA")["exit_evidence"][0]
        self.assertEqual(terms["cash_usd"], "11.45")
        self.assertEqual(terms["contingent"]["maximum_usd"], "3.00")
        self.assertIsNone(terms["contingent"]["realized_usd"])
        self.assertEqual(terms["suspension_before_open"], "2025-08-28")

    def test_mixed_terms_and_market_holiday(self):
        mixed = exits.report("2025-07-18", symbol="ANSS")["exit_evidence"][0]
        self.assertEqual((mixed["cash_usd"], mixed["successor_units"], mixed["successor"]),
                         ("199.91", "0.3399", "Synopsys"))
        self.assertFalse(exits.report("2025-11-27", symbol="IPG")["exit_evidence"])
        ipg = exits.report("2025-11-28", symbol="IPG")["exit_evidence"][0]
        self.assertEqual(ipg["successor_units"], "0.344")
        self.assertIsNone(ipg["cash_usd"])

    def test_same_symbol_different_deletion_cannot_inherit_terms(self):
        with patch.dict(exits._EXITS, {("HES", "2025-07-22"): exits._EXITS["HES", "2025-07-23"]},
                        clear=True):
            row = exits.report("2025-07-24", symbol="HES")["removals"][0]
            self.assertIsNone(row["merger_filing"])
        with self.assertRaises(ValueError):
            exits.report("2026-01-01")
