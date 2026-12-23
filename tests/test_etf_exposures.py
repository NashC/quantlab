from unittest import TestCase

from quantlab.etf_exposures import classify


class ExposureTests(TestCase):
    def test_issuer_target_and_unknown_objective(self):
        item = dict(classification_review="issuer_review", asset_class="Commodity",
                    issuer_target=2, name="ProShares Ultra Bloomberg Natural Gas")
        self.assertEqual(classify(item), dict(asset="Commodity", exposure="Leveraged",
                                               flagged=True, reviewed=True, basis="Issuer review"))
        self.assertEqual(classify(dict(item, issuer_target=-1))["exposure"], "Inverse")
        self.assertFalse(classify(dict(item, issuer_target=None))["flagged"])

    def test_frozen_signals_stay_separate_from_reviews(self):
        for name in ("MicroSectors FANG+ Index -3X Inverse Leveraged ETN",
                     "Direxion Daily Small Cap Bear 3X Shares", "ProShares UltraPro Short QQQ",
                     "Fund −1.5x ETF"):
            with self.subTest(name=name):
                result = classify(dict(name=name))
                self.assertEqual(result["exposure"], "Leveraged inverse")
                self.assertTrue(result["flagged"])
                self.assertFalse(result["reviewed"])
                self.assertEqual(result["basis"], "Name signal")
        self.assertTrue(classify(dict(leverage="amplified_signal"))["flagged"])
        self.assertFalse(classify(dict(code="BOIL"))["flagged"])

    def test_ambiguous_and_ungeared(self):
        for name in ("Ultra-Short Duration ETF", "ProShares Short-Term Bond ETF",
                     "Long Short ETF", "Fund 1X ETF"):
            self.assertFalse(classify(dict(name=name))["flagged"])
        item = dict(name="Bear 3X ETF", classification_review="ambiguous_identity")
        self.assertEqual(classify(item)["basis"], "Identity unresolved")

    def test_asset_backfill_only(self):
        for name, asset in (("iShares iBonds Dec 2029 Term Corporate ETF", "Fixed income"),
                            ("ProShares Ultra Euro", "Currency"), ("Cybersecurity ETF", "Equity"),
                            ("Financial Preferred ETF", "Preferred"), ("Global X ETF", "Unknown")):
            self.assertEqual(classify(dict(name=name, asset_class="Unknown"))["asset"], asset)
        self.assertEqual(classify(dict(name="Dividend", asset_class="Real estate"))["asset"],
                         "Real estate")
