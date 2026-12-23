from decimal import Decimal
from fractions import Fraction
import hashlib
import sqlite3
from unittest import TestCase

import duckdb

from quantlab import additions_pilot as p, pilot_projection as projection, world_database
from quantlab.codec import json_bytes


class PilotTests(TestCase):
    def test_known_lineage_excludes_future_capture(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE responses(job,sha256,rows,state,issues,reserved,received,original_zlib)")
            row = ("a","hash",2,"STORED","{}","one","two",b"value")
            db.execute("INSERT INTO responses VALUES (?,?,?,?,?,?,?,?)",row)
            db.execute("INSERT INTO responses VALUES (?,?,?,?,?,?,?,?)",("b",*row[1:]))
            expected = hashlib.sha256(json_bytes([1,*row[:-1]])).hexdigest()
            self.assertEqual(set(projection.checked_subset(db,{"a"},1,expected)),{"a"})
            with self.assertRaisesRegex(ValueError,"Missing"):
                projection.checked_subset(db,{"b"},1,expected)
            db.execute("UPDATE responses SET received='other'")
            with self.assertRaisesRegex(ValueError,"prefix"):
                projection.checked_subset(db,{"a"},1,expected)

    def test_exact_round_trip_after_signal(self):
        days=p.calendar()
        self.assertEqual((len(days),days[1]),(22,"2024-06-25"))
        prices={"X":[Decimal(9999),Decimal(10)]+[Decimal(11)]*20,
                "Y":[Decimal(1),Decimal(20)]+[Decimal(18)]*20}
        report=p.account(prices,["X","Y"],days)
        final=10000*Fraction(2000,2001)*Fraction(1999,2000)
        self.assertAlmostEqual(float(report["ending_cash"]),float(final))
        self.assertEqual(len(report["marks"]),22)
        with self.assertRaisesRegex(ValueError,"duplicate"):
            p.account(prices,["X","X"],days)
        prices["X"][0]=Decimal(10)
        self.assertEqual(p.account(prices,["X","Y"],days),report)

    def test_no_dropping_names_or_ignoring_actions(self):
        days=p.calendar()
        data={k:dict(ticker=k,eligible=True,known_on="2024-06-10",effective=p.ENTRY) for k in p.STOCKS}
        with duckdb.connect() as db:
            db.execute(world_database.DDL)
            db.execute("""INSERT INTO listings (market,code,isin,currency,asset_class)
                VALUES ('US','SPY','US78462F1030','USD','ETF')""")
            for i,k in enumerate(p.CODES):
                for j,kind in enumerate(["eod","splits","div"]):
                    db.execute("""INSERT INTO receipts(id,market,code,kind,source_rows,intake_state,issues)
                          VALUES (?,'US',?,?,?,?,?)""",[3*i+j,k,kind,
                           len(days) if j==0 else 0,"STORED" if j==0 else "REVIEW",
                           "{}" if j==0 else '{"empty":1}'])
                db.execute("""INSERT INTO prices(id,session,open_price,low,high,close_price,adjusted_close,volume)
                    SELECT ?,unnest(?::DATE[]),5,4,6,5,5,10""",[3*i,days])
            self.assertEqual(len(p.inputs(db,data,days)[0]),4)
            with self.assertRaisesRegex(ValueError,"cohort"):
                p.inputs(db,{},days)
            db.execute("INSERT INTO splits(id,ex_date) VALUES (1,'2024-07-09')")
            with self.assertRaisesRegex(ValueError,"ledger"):
                p.inputs(db,data,days)
            db.execute("DELETE FROM splits")
            db.execute("UPDATE receipts SET source_rows=1 WHERE id=2")
            with self.assertRaisesRegex(ValueError,"intake"):
                p.inputs(db,data,days)
            db.execute("UPDATE receipts SET source_rows=0 WHERE id=2")
            db.execute("DELETE FROM prices WHERE id=0")
            with self.assertRaisesRegex(ValueError,"Missing"):
                p.inputs(db,data,days)
