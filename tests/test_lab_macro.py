"""Independent arithmetic and visibility checks for the synthetic macro explorer."""

import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from quantlab.codec import json_bytes
from quantlab.dashboard import lab_macro

CPI = "cpi_yoy_percent"
JOBS = "unemployment_percent"
CREDIT = "nonfinancial_cp_90d_a2p2_minus_aa_bp"


class MacroExplorerTests(unittest.TestCase):
    def setUp(self):
        page = json.loads(json_bytes(lab_macro.build()))
        self.assertTrue(page["synthetic"])
        self.first, self.second, self.third = page["decisions"]

    def test_decisions_exclude_unreleased_data_and_future_expiry(self):
        self.assertNotIn("changes", self.first)
        for day, panel in enumerate((self.first, self.second, self.third), 14):
            self.assertEqual(panel["at_utc"], f"2024-02-{day}T18:00:00+00:00")
            self.assertEqual(panel["basis"], "historical_reconstruction")
            self.assertEqual(panel["vintage"], str(date(2024, 2, day) - timedelta(days=1)))
            for observations in panel["observations"].values():
                for row in observations.values():
                    self.assertLessEqual(row["start"], panel["vintage"])
                    self.assertNotIn("end", row)
        self.assertNotIn("2024-02-13", self.first["indicators"][CREDIT])
        rows = lab_macro._samples()
        rows["CPIAUCSL"][-1] = ("2023-01-01", "102", "2024-02-14", ".")
        with patch.object(lab_macro, "_samples", return_value=rows):
            earlier, later, _ = lab_macro.build()["decisions"]
        self.assertEqual(earlier, self.first)
        self.assertNotEqual(later, self.second)

    def test_base_year_revisions_and_earlier_unemployment(self):
        self.assertEqual(float(self.first["summary"][CPI]["value"]), 3)
        row, = self.second["changes"]["indicators"][CPI]
        self.assertEqual((row["date"], row["kind"]), ("2024-01-01", "revised"))
        self.assertAlmostEqual(float(row["current"]), 200 / 101)
        self.assertAlmostEqual(float(row["change"]), 200 / 101 - 3)
        self.assertEqual(self.second["changes"]["indicators"][JOBS], [])
        change, = self.third["changes"]["indicators"][JOBS]
        self.assertEqual((change["date"], change["change"]), ("2023-12-01", "0.3"))
        self.assertEqual(self.third["summary"][JOBS]["value"], "4.1")

    def test_gap_is_never_a_zero_or_a_stale_value(self):
        for panel, value in zip((self.first, self.second, self.third), ("26.00", None, "24.00")):
            self.assertEqual(panel["summary"][CREDIT]["value"], value)
            self.assertIsNone(panel["indicators"][CREDIT]["2024-02-07"])
        self.assertEqual(self.second["summary"][CREDIT]["last_available_date"], "2024-02-12")
        self.assertEqual(self.second["summary"][CREDIT]["observation_age_days"], 2)
        restored, = self.third["changes"]["indicators"][CREDIT]
        self.assertEqual(restored["kind"], "restored")
        self.assertIsNone(restored["change"])

    def test_visible_vintage_accounts_for_both_operands(self):
        for panel in (self.first, self.second, self.third):
            for dates in panel["input_vintages"].values():
                self.assertLessEqual(max(dates.values()), panel["vintage"])
        self.assertEqual(self.first["input_vintages"][CPI]["2024-01-01"], "2024-02-12")
        self.assertEqual(self.second["input_vintages"][CPI]["2024-01-01"], "2024-02-14")
        self.assertEqual(self.third["input_vintages"][CREDIT]["2024-02-13"], "2024-02-15")
        self.assertEqual(self.third["input_vintages"][JOBS]["2023-12-01"], "2024-02-15")
