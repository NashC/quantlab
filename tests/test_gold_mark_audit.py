import unittest
import duckdb

from quantlab.gold_lab import leg
from quantlab.gold_mark_audit import SQL


class SensitivityTests(unittest.TestCase):
    def test_entry_and_exit_controls(self):
        scope = dict(days=["2019-01-02","2019-01-03","2019-01-04"],last={"1":2})
        def run(bars, estimate=False):
            return leg({1:[(1,"ABC",1)]},"momentum_63",dict(count=1,estimate=estimate),
                       scope,[1],2,{1:bars},{},mark_returns={(1,1):.03,(1,2):.04})
        self.assertEqual(run({})["blocker"]["kind"],"execution")
        self.assertEqual(run({1:(0,10)})["values"]["1"][1],.04)
        self.assertEqual(run({1:(0,10),2:(.07,11)})["values"]["1"][1],.07)
        self.assertEqual(run({1:(0,10)},True)["blocker"]["kind"],"mark")

        scope["last"]["1"] = 1
        self.assertEqual(run({1:(0,10)})["blocker"]["kind"],"exit")

    def test_reconstruct_only_unambiguous_cash(self):
        with duckdb.connect() as db:
            db.execute("""
                create table candidates as select 1 id,2 i,98.0::double px,98.0::double adj,
                    10 status,false recovered,false unmatched,2 volume,-.01::double ret;
                create table bars as select 1 id,1 i,100 px,99 adj,9 status,false recovered;
                create table strict_marks as select id,i,px from bars;
                create table sessions as select 2 i,date '2019-02-01' as day;
                create table actions as select 1 id,2 i,1 amount,1 receipt,1 events,
                    'cash' kind,false wrong_unit,date '2019-02-01' ex_date;
                create table excluded(id int,i int);
            """)
            self.assertAlmostEqual(db.sql(SQL).fetchone()[3],-.01)
            for change in ["update candidates set volume=0","update candidates set adj=97",
                           "update candidates set ret=0","update actions set wrong_unit=true",
                           "update actions set events=2","update actions set ex_date='2019-02-02'",
                           "insert into excluded values (1,2)","delete from strict_marks",
                           "insert into actions select * from actions"]:
                with self.subTest(change=change):
                    db.execute("begin")
                    db.execute(change)
                    self.assertEqual(db.sql(SQL).fetchall(),[])
                    db.execute("rollback")

    def test_sensitivity_cannot_be_loaded_as_strict(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quantlab.gold_scan import matched

        with TemporaryDirectory() as folder:
            path = Path(folder)/"cash_sensitivity.csv"
            path.write_text("snapshot,status\na:sensitivity:b,complete\n")
            with self.assertRaisesRegex(ValueError,"different snapshot"):
                matched(path,"a")
