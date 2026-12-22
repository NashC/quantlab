"""Issuer objectives describe the current fund, never historical membership."""
from unittest import TestCase

from quantlab import instrument_rules as rules


class ExposureReviewTests(TestCase):
    def test_explorer_shows_target_only_on_exact_identity(self):
        from quantlab.archive_qualification import _classification
        isin, name, *_ = rules.REVIEW["TWM"]
        item = dict(code="TWM",isin=isin,name=name,currency="USD",population="active",identities=1)
        self.assertEqual(_classification(item,"2025-12-31")["issuer_target"],-2)
        for fields in [dict(identities=2),dict(isin="OTHER"),dict(population="delisted"),dict(name="Other")]:
            self.assertIsNone(_classification(dict(item,**fields),"2025-12-31")["issuer_target"])

    def test_daily_equity_targets(self):
        for ticker, expected in {
                "UMDD":3, "URTY":3, "TPOR":3, "EURL":3, "CHAU":2, "XPP":2, "SAA":2, "UCC":2,
                "YXI":-1, "FXP":-2, "TWM":-2, "EPV":-2, "YANG":-3, "FAZ":-3, "SRTY":-3}.items():
            with self.subTest(ticker=ticker):
                isin, name, *_ = rules.REVIEW[ticker]
                fund = rules.classify(dict(code=ticker, isin=isin, name=name, currency="USD",
                                           population="active", identities=1))
                self.assertEqual((fund["asset"], fund["strategy"], fund["objective"]),
                                 ("equity", "daily_target", expected))
                self.assertEqual(fund["leverage"], "unit" if abs(expected)==1 else "amplified")
                self.assertEqual(fund["direction"], "inverse" if expected<0 else "long")

    def test_producers_are_equities_and_active_funds_have_no_inferred_multiple(self):
        for ticker in ("REMX", "URA", "LIT", "ARKK", "NERD"):
            with self.subTest(ticker=ticker):
                isin, name, *_ = rules.REVIEW[ticker]
                row = dict(code=ticker, isin=isin, name=name, population="active", identities=1, currency="USD")
                fund = rules.classify(row)
                self.assertEqual(fund["asset"], "equity")
                self.assertEqual(fund["objective"], None if ticker in {"ARKK","NERD"} else 1)
                self.assertEqual(rules.classify(dict(row, isin="OTHER"))["review"], "identity_mismatch")
