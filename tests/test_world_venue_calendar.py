from datetime import date
import unittest

from quantlab.world_venue_calendar import cohort_diagnostic


class FirstVenueCalendarTests(unittest.TestCase):
    def test_audit_scope_and_known_session_gap(self):
        result = cohort_diagnostic("TO", "XIU", venue="TO", isin="CA46428D1087", quote_units="CAD", sessions=[
            "2010-01-04", date(2026, 11, 30), "2026-12-02", "2026-12-18",
        ])
        self.assertEqual(result["state"], "screened")
        self.assertEqual(result["calendar"], "XTSE")
        self.assertEqual((result["observed_sessions"], result["expected_sessions"], result["missing_sessions"],
                          result["off_calendar_sessions"]), (2, 3, 1, 0))

    def test_mismatched_units_and_unknown_listing_do_not_claim_coverage(self):
        mismatch = cohort_diagnostic("LSE", "SHEL", venue="LSE", isin="GB00BP6MXD84", quote_units="GBP",
                                     sessions=["2026-12-01", "2026-12-02"])
        self.assertEqual(mismatch["state"], "directory_mismatch")
        self.assertNotIn("expected_sessions", mismatch)
        self.assertIsNone(cohort_diagnostic("TO", "OTHER", venue="TO", isin="CA46428D1087",
                                            quote_units="CAD", sessions=[]))

    def test_weekend_without_a_session_reports_insufficient_coverage(self):
        result = cohort_diagnostic("XETRA", "SAP", venue="XETRA", isin="DE0007164600", quote_units="EUR",
                                   sessions=["2026-11-28", "2026-11-29"])
        self.assertEqual(result["state"], "insufficient_coverage")
        self.assertIsNone(result["missing_sessions"])
        self.assertEqual(result["off_calendar_sessions"], 2)
