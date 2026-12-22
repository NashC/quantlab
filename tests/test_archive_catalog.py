from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from quantlab import archive_catalog as catalog, instrument_rules as rules


def listing(name, code="TEST", **fields):
    row = dict(code=code, name=name, isin="TESTISIN", currency="USD", population="active",
               identities=1, receipt=2, ordinal=1, receipt_hash="a"*64, received="2026-12-13",
               venue="BATS")
    return dict(row, **fields)


class RuleTests(TestCase):
    def test_issuer_identity_is_exact(self):
        for code, (isin, name, asset, multiple, url, product, strategy) in rules.REVIEW.items():
            with self.subTest(code=code):
                row = listing(name, code, isin=isin)
                data = rules.classify(row)
                self.assertEqual(data["objective"], multiple)
                self.assertEqual(data["asset"], asset)
                self.assertTrue(url.startswith("https://"))
                self.assertEqual(data["product"], product)
                self.assertEqual(data["strategy"], strategy)
                for field in ("asset", "product", "strategy"):
                    self.assertEqual(data["evidence"][field]["evidence"], url)
                if multiple is None:
                    self.assertEqual(data["direction"], "inverse" if strategy=="short_futures" else "unknown")
                    self.assertEqual(data["leverage"], "unknown")
                else:
                    self.assertEqual(data["evidence"]["direction"]["evidence"], url)
                for changed in [dict(isin="OTHER"), dict(population="delisted"),
                                dict(name=name+" changed"), dict(identities=2), dict(currency="CAD")]:
                    bad = rules.classify(dict(row, **changed))
                    self.assertEqual(bad["review"], "identity_mismatch")
                    self.assertIsNone(bad["objective"])

    def test_reorganization_is_not_issuer_approval(self):
        row = listing("WisdomTree Continuous Commodity Index Fund", "GCC", isin="US97717Y6831")
        info = rules.classify(row)
        self.assertEqual(info["review"], "reorganization_review")
        self.assertIn("reorganization_review", catalog._reasons(dict(row, **info), ("etn",)))

    def test_counterexamples(self):
        for name in ["Ultra Short Duration Bond ETF", "Short-Term Treasury ETF",
                     "Short Term VIX Futures ETF", "Long/Short Equity ETF",
                     "Ultrashort Bond ETF", "Invesco BulletShares 2030 ETF"]:
            data = rules.classify(listing(name))
            self.assertEqual(data["direction"], "unknown", name)
            self.assertEqual(data["leverage"], "unknown", name)
        for name, field, expected in [
            ("Daily Gold Miners Bull 2X ETF","asset","equity"),
            ("Gold Explorers ETF","asset","equity"),
            ("United States Brent Oil Fund LP","asset","commodity"),
            ("Equity Low Volatility ETF","asset","equity"),
            ("ProShares UltraPro Short QQQ","direction","inverse"),
            ("Example −3X Note","direction","inverse"),
            ("Daily Bear 1X ETF","leverage","unit"),
            ("Ultra VIX Short-Term Futures ETF","asset","volatility"),
            ("Example Exchange-Traded Notes","product","etn"),
            ("ETNA","product","etf_candidate"),
            (None,"asset","unknown"),
            ("Dividend ETF","leverage","unknown"),
        ]:
            self.assertEqual(rules.classify(listing(name))[field], expected, name)


class CatalogTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        isin, name = rules.REVIEW["SPY"][:2]
        self.rows = [listing(name, "SPY", isin=isin),
                     listing("Inverse 2X ETN", "BAD", ordinal=2),
                     listing("Example ETF", "UNK", ordinal=3),
                     listing("Old Fund", "OLD", ordinal=4, population="delisted")]
        self.cp = dict(responses=23)
        self.key = catalog.build(self.folder, self.cp, self.rows)
        self.packet = dict(source=dict(checkpoint=self.cp, pin=None), research_authorized=False,
                           symbols=["BAD","SPY","UNK"], instruments=self.rows)

    def test_filter_never_expands_qualification(self):
        with patch.object(catalog.archive_matrix, "_load", return_value=(self.packet, None)):
            def select(policy):
                return catalog.select(self.folder, self.key, self.folder, "matrix", policy)
            self.assertEqual(select("qualified")["symbols"], self.packet["symbols"])
            self.assertEqual(select("screen_geared")["symbols"], ["SPY","UNK"])
            self.assertEqual(select("screen_geared")["exclusions"]["BAD"], ["etn","amplified","inverse"])
            self.assertEqual(select("reviewed_equity")["symbols"], ["SPY"])
            self.assertEqual(select("reviewed_equity"), select("reviewed_equity"))
            with self.assertRaisesRegex(ValueError, "Unknown catalog"):
                select("unregistered")
            self.packet["source"]["pin"] = "other"
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                select("qualified")

    def test_reproducible_private_and_corruption(self):
        self.assertEqual(catalog.build(self.folder, self.cp, self.rows[::-1]), self.key)
        path = self.folder/(self.key+".sqlite")
        self.assertFalse(path.stat().st_mode & 0o077)
        self.assertEqual(catalog.summary(self.folder, self.key)["counts"]["population"]["delisted"], 1)
        with patch.object(rules, "VERSION", "future"):
            with self.assertRaisesRegex(ValueError, "Stale"):
                catalog.summary(self.folder, self.key)
        path.write_bytes(path.read_bytes()+b"x")
        with self.assertRaisesRegex(ValueError, "checksum"):
            catalog.summary(self.folder, self.key)

    def test_missing_and_repeated_addresses_fail(self):
        meta, rows = catalog._read(self.folder, self.key)
        for bad in [rows[1:], rows + rows[:1]]:
            with self.assertRaisesRegex(ValueError, "directories"):
                catalog._select(meta, bad, self.packet, "qualified")
