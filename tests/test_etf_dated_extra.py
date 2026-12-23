from unittest import TestCase

from quantlab import etf_dated, etf_dated_extra as extra


class AddedDisclosuresTests(TestCase):
    def test_no_early_use(self):
        row = dict(name="ProShares UltraPro Short Russell2000", code="SRTY")
        for day in ("2017-10-01", "2018-06-12"):
            self.assertEqual(extra.classify(row, day), etf_dated.classify(row, day))
        result = extra.classify(row, "2018-06-13")
        self.assertEqual(result["exposure"], "Leveraged inverse")
        self.assertEqual(result["available"], "2018-06-12")
        self.assertEqual(result["effective"], "2018-06-12")
        self.assertIn("d590354d497.htm", result["source"])

    def test_unit_inverse_and_multiple(self):
        row = dict(code="SH", name="ProShares Short S&P500", leverage="unit")
        self.assertEqual(extra.classify(row, "2021-01-04")["exposure"], "Inverse")
        bond = dict(code="UBT", name="ProShares Ultra 20+ Year Treasury")
        result = extra.classify(bond, "2021-01-04")
        self.assertEqual(result["asset"], "Fixed income")
        self.assertEqual(result["exposure"], "Leveraged")

    def test_conflict_or_missing(self):
        row = dict(code="PSQ", name="ProShares Short QQQ")
        for change in (dict(direction="long"), dict(issuer_target=-2),
                       dict(leverage="amplified"), dict(asset_class="Commodity"),
                       dict(classification_review="ambiguous_identity"), dict(name=None)):
            self.assertFalse(extra.classify(dict(row, **change), "2024-01-03")["reviewed"])

    def test_additive_only(self):
        self.assertTrue(extra._RECORDS.keys().isdisjoint(etf_dated._RECORDS))
        self.assertEqual(len(extra._RECORDS), 62)
        for code, (name, *_) in etf_dated._RECORDS.items():
            item = dict(code=code, name=name)
            for day in ("2018-07-01", "2024-03-01"):
                self.assertEqual(extra.classify(item, day), etf_dated.classify(item, day))
