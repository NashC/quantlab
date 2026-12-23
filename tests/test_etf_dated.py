from unittest import TestCase

from quantlab.etf_dated import classify


class DatedMandatesTests(TestCase):
    def setUp(self):
        self.oil = dict(code="UCO", name="ProShares Ultra Bloomberg Crude Oil")
        self.gas = dict(code="BOIL", name="ProShares Ultra Bloomberg Natural Gas")
        self.short = dict(code="SQQQ", name="ProShares UltraPro Short QQQ")

    def test_effective_boundary_after_publication(self):
        self.assertFalse(classify(self.oil, "2020-09-16")["flagged"])
        row = classify(self.oil, "2020-09-17")
        self.assertEqual(row["asset"], "Commodity")
        self.assertEqual(row["available"], "2020-09-10")
        self.assertEqual(row["effective"], "2020-09-17")
        self.assertEqual(row["exposure"], "Leveraged")
        self.assertTrue(row["source"].startswith("https://www.sec.gov/"))

    def test_same_day_with_unknown_publication_time(self):
        self.assertIsNone(classify(self.gas, "2021-03-30")["source"])
        self.assertTrue(classify(self.gas, "2021-03-31")["reviewed"])

    def test_short_filing_precedes_prospectus(self):
        self.assertFalse(classify(self.short, "2020-09-30")["reviewed"])
        self.assertEqual(classify(self.short, "2020-10-01")["exposure"], "Leveraged inverse")

    def test_missing_and_conflicting(self):
        for change in (dict(name="Other"), dict(code="XX"), dict(asset_class="Equity"),
                       dict(direction="inverse"), dict(issuer_target=-2), dict(leverage="unit"),
                       dict(classification_review="ambiguous_identity")):
            row = classify(dict(self.oil, **change), "2022-01-03")
            self.assertFalse(row["flagged"])
            self.assertEqual(row["asset"], "Unknown")
            self.assertIsNone(row["source"])

    def test_fractional_inverse_and_invalid_date(self):
        vix = dict(code="SVXY", name="ProShares Short VIX Short-Term Futures ETF")
        self.assertEqual(classify(vix, "2018-02-28")["exposure"], "Inverse")
        self.assertFalse(classify(dict(vix, leverage="amplified"), "2018-02-28")["reviewed"])
        with self.assertRaises(ValueError):
            classify(vix, "2020-02-30")
