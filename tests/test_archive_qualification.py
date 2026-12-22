from unittest import TestCase
from unittest.mock import patch

import test_explore as fixtures
from quantlab import archive_qualification as archive, explore_inputs, world_quality


class QualificationTests(TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.days = ["2025-03-31","2025-04-01","2025-04-02"]
        self.source = dict(database=self.fx.database,quality=self.fx.quality)

    def pin(self):
        return explore_inputs.pin(self.fx.database,self.fx.quality,self.fx.root/"pins",
                                  addresses=["US:BIL","US:QQQ","US:ZERO"])

    def test_private_snapshot_survives_default_umask(self):
        from quantlab.archive_matrix import _snapshot
        with _snapshot(self.source) as source:
            self.assertEqual(source["quality"].stat().st_mode & 0o077,0)
            result = archive.qualify(source,self.days,lambda *_:None)
            self.assertEqual(len(result["instruments"]),6)

    def test_scoped_archive_matches_private_pin(self):
        db, pin = {}, {}
        report = archive.qualify(self.source,self.days,db.__setitem__)
        self.assertFalse(report["research_authorized"])
        self.assertEqual(list(db),["BIL","QQQ","ZERO"])
        self.assertEqual(len(report["instruments"]),6)
        from quantlab.archive_matrix import _ready
        self.assertEqual(_ready(report["instruments"]),list(db))
        for rows in db.values():
            self.assertTrue(all(float(obs["dollar_volume"])>0 and "state" not in obs for obs in rows))
        for item in report["instruments"]:
            self.assertEqual(bool(item["reasons"]),item["code"] not in db)
        snapshot = archive.qualify(dict(bundle=self.pin()),self.days,pin.__setitem__)
        self.assertEqual(snapshot["checkpoint"],report["checkpoint"])
        self.assertEqual(db,pin)
        originals = {row["code"]:row for row in report["instruments"]}
        for row in snapshot["instruments"]:
            self.assertEqual(row, originals[row["code"]])
            self.assertTrue(row["classification_version"])
            self.assertIn(row["confidence"], ("high","moderate","unknown"))

    def test_duplicate_identity_and_invalid_prices(self):
        body, metadata = explore_inputs.read_bundle(self.pin())
        a,b,c = body["histories"]
        a["listing"]["isin"]=" "+b["listing"]["isin"].lower()
        c["prices"][1]["volume"]="0"
        with patch.object(explore_inputs,"read_bundle",return_value=(body,metadata)):
            report = archive.qualify(dict(bundle="test"),self.days,lambda *_:self.fail())
        self.assertTrue(all(row["state"]=="BLOCKED" for row in report["instruments"]))
        self.assertIn("Duplicate ISIN",report["instruments"][0]["reasons"][0])

    def test_bad_calendar_and_unmatched_quality_stop_before_emit(self):
        with self.assertRaises(ValueError):
            archive.qualify(self.source,self.days[::2],lambda *_:self.fail())
        quality = world_quality.read_snapshot(self.fx.quality)
        quality["report"]["checkpoint"]["responses"] += 1
        with patch.object(world_quality,"read_snapshot",return_value=quality):
            with self.assertRaisesRegex(ValueError,"matching"):
                archive.qualify(self.source,self.days,lambda *_:self.fail())


class DirectoryClassificationTests(TestCase):
    def test_issuer_review_is_bound_to_exact_listing(self):
        from quantlab import instrument_rules
        isin, name = instrument_rules.REVIEW["SPY"][:2]
        row = dict(code="SPY", name=name, identities=1, population="active", currency="USD", isin=isin)
        classified = archive._classification(row,"2025-12-31")
        self.assertEqual(classified["asset_class"], "Equity")
        self.assertEqual(classified["confidence"], "high")
        self.assertEqual(classified["classification_source"], instrument_rules.REVIEW["SPY"][4])
        for changed in [dict(isin=isin.lower()),dict(population="delisted"),dict(name="Treasury ETF"),
                        dict(currency="CAD"),dict(identities=2)]:
            with self.subTest(changed=changed):
                other = archive._classification(dict(row,**changed),"2025-12-31")
                self.assertNotEqual(other["confidence"],"high")
                self.assertNotEqual(other["classification_source"],classified["classification_source"])
        row.pop("population")
        self.assertNotEqual(archive._classification(row,"2025-12-31")["confidence"],"high")
        self.assertEqual(archive._classification(row,"2025-12-31",ambiguous=True)["asset_class"],"Unknown")

    def test_name_clue_and_dated_caveats_are_distinct(self):
        from quantlab import mandate_history
        row = dict(code="TFI", name="US Municipal Bond ETF", identities=1,
                   population="active",currency="USD",isin=mandate_history.IDENTITIES["TFI"])
        result = archive._classification(row,"2025-06-02")
        self.assertEqual(result["asset_class"],"Fixed income")
        self.assertEqual(result["confidence"],"moderate")
        self.assertIn("Name match",result["classification_source"])
        self.assertIn("2025-06-02 benchmark",result["mandate_caveat"])
        self.assertFalse(archive._classification(row,"2025-05-30")["mandate_caveat"])
        self.assertFalse(archive._classification(dict(row,isin="other"),"2025-06-02")["mandate_caveat"])
        other = archive._classification(dict(row,name="Mystery ETF",code="TEST"),"2025-06-02")
        self.assertEqual(other["asset_class"],"Unknown")
        self.assertEqual(other["leverage"],"unknown")
