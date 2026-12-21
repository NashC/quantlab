import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from datetime import date

from quantlab.calendar import xnys
from quantlab import historian, studio_global, world_database, world_quality, world_trade_dates


class GlobalStudioTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = folder / (world_trade_dates.VINTAGE+".sqlite")
        self.database = folder / "world.duckdb"
        self.snapshot = folder / "report.json.gz"
        self.archive = historian.connection(self.source,create=True)
        self.addCleanup(self.archive.close)
        self.enterContext(patch.object(world_database, "room"))
        self.enterContext(patch.object(historian,"capacity",return_value={"restore_bytes":0}))
        self.save("exchanges",[dict(Code="US",CountryISO2="US"),dict(Code="TO",CountryISO2="CA")])
        self.save("active US",[dict(Code=s,Name=s,Exchange="NYSE",Currency="USD",Type="ETF",
                                    Isin="US1234567890") for s in ("TEST","OTHER")])
        self.save("active TO",[dict(Code=s,Name=s,Exchange="TO",Currency="CAD",Type="ETF",
                                    Isin="CA46428D1087") for s in ("XIU","OTHER")])
        self.save("eod TO XIU",[dict(date="2025-01-02",open=10,high=10,low=10,close=10,
                                      adjusted_close=10,volume=100)])
        self.save("div TO XIU",[])
        self.save("splits TO XIU",[])
        world_database.refresh(self.source,self.database)
        proof=world_database.refresh(self.source,self.database,verify=True)
        self.report,self.index=world_quality.build(self.database,self.source,proof=proof)
        world_quality.write_snapshot(self.snapshot,self.report,self.index)

    def save(self,job,payload):
        body=json.dumps(payload).encode()
        seq,=self.archive.execute("SELECT count(*) FROM responses").fetchone()
        stamp=f"2026-12-13T00:00:{seq:02}+00:00"
        historian.save(self.archive,job,dict(status="ok",job=job,sha256=historian.digest(body),
                                              reserved=stamp,received=stamp),body)

    def check(self,year=2025,market=None):
        return studio_global.build(self.database,self.snapshot,self.source,year,market,True)

    def test_market_gaps_and_distinct_addresses(self):
        result=self.check()
        json.dumps(result)
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["addresses"],4)
        self.assertEqual(result["candidates"],0)
        self.assertEqual(sum(g["counts"]["addresses"] for g in result["groups"]),4)
        by_code={r["code"]:r for r in self.check(market="TO")["instruments"]}
        self.assertEqual(len(by_code),2)
        xiu=by_code["XIU"]
        self.assertEqual((xiu["country"],xiu["calendar"]),("CA","XTSE"))
        self.assertGreater(xiu["missing_sessions"],200)
        self.assertIn("quote_units_or_fx_unverified",xiu["reasons"])
        self.assertNotIn("missing_split_response",xiu["reasons"])
        self.assertIsNone(by_code["OTHER"]["missing_sessions"])
        self.assertIn("UNSTARTED",by_code["OTHER"]["reasons"])
        self.assertIn("provisional_calendar_only",xiu["reasons"])

    def test_unknown_market_is_not_empty_coverage(self):
        with self.assertRaisesRegex(ValueError,"Unknown listing market"):
            self.check(market="XX")

    def test_receipt_identity_and_quality_gate(self):
        self.archive.execute("UPDATE responses SET sha256=? WHERE job='exchanges'",("a"*64,))
        self.archive.commit()
        with self.assertRaisesRegex(ValueError,"exchange receipt"):
            self.check()
        self.report["checkpoint"]["receipt_lineage_sha256"]="f"*64
        world_quality.write_snapshot(self.snapshot,self.report,self.index,replace=True)
        with self.assertRaisesRegex(ValueError,"receipt history"):
            self.check()

    def test_complete_sessions_and_ambiguous_identity(self):
        first,last=date(2025,1,1),date(2025,12,31)
        sessions=xnys(first,last).sessions_in_range(first,last)
        self.save("delisted US",[dict(Code="OTHER",Name="Different company",Exchange="NYSE",
                                     Currency="USD",Type="Common Stock",Isin="US0605051046")])
        self.save("eod US TEST",[dict(date=str(d.date()),open=10,high=10,low=10,close=10,
                                       adjusted_close=10,volume=100) for d in sessions])
        self.save("div US TEST",[])
        self.save("splits US TEST",[])
        world_database.refresh(self.source,self.database)
        proof=world_database.refresh(self.source,self.database,verify=True)
        with self.assertRaisesRegex(ValueError,"matching replay-verified"):
            self.check()
        report,index=world_quality.build(self.database,self.source,proof=proof)
        world_quality.write_snapshot(self.snapshot,report,index,replace=True)
        result=self.check(market="US")
        self.assertEqual(result["addresses"],2)
        by_code={r["code"]:r for r in result["instruments"]}
        self.assertIn("identity_unresolved",by_code["OTHER"]["reasons"])
        self.assertEqual(by_code["TEST"]["missing_sessions"],0)
        self.assertTrue(by_code["TEST"]["candidate"],by_code["TEST"])
