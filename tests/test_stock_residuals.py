import json
from unittest import TestCase

import duckdb
from quantlab import stock_archive_actions, stock_residuals as residuals, world_database


class ResidualTests(TestCase):
    def setUp(self):
        self.db=self.enterContext(duckdb.connect(":memory:"))
        self.db.execute(world_database.DDL)
        self.db.execute("CREATE TEMP TABLE stock_scope AS SELECT unnest(['FNGR','MOB','VYNE','JTAI']) code")
        self.db.execute("""CREATE TEMP TABLE stock_bars AS SELECT code, d::DATE AS session,
            10::DECIMAL(38,16) close_price,10::DECIMAL(38,16) adjusted_close,true AS valid
            FROM stock_scope CROSS JOIN unnest(?) t(d)""",[residuals.sessions()])
        self.db.execute("""INSERT INTO receipts(id,job,kind,market,code,sha256,source_rows,intake_state,issues)
            SELECT row_number() OVER (ORDER BY code,kind),kind||' US '||code,kind,'US',code,
                repeat('a',64),0,'REVIEW','{"empty":1}' FROM stock_scope
                CROSS JOIN (VALUES ('div'),('splits')) k(kind)""")

    def run_report(self):
        stock_archive_actions.classify(self.db)
        report=residuals.investigate(self.db)
        json.dumps(report,allow_nan=False)
        return report

    def test_non_session_action_interrupts_constant_factor(self):
        dates=["2024-01-05","2024-01-08","2024-01-09"]
        bars=list(zip(dates,[10]*3,[10,12,12]))
        row=residuals._one("ABC",bars,{"2024-01-06":[("cash",1)]},
                           {dates[1]:(2000,False)},dates)
        self.assertEqual(row["classifications"],{"off_calendar_action_gap":1})
        self.assertEqual(row["ordinary_by_spell_fit"],{})

    def test_empty_and_mismatched_summary(self):
        self.assertEqual(self.run_report()["totals"]["unexplained"],0)
        self.db.execute("UPDATE stock_action_review SET unexplained=1")
        with self.assertRaisesRegex(ValueError,"totals"):
            residuals.investigate(self.db)

    def test_rounding_pair_can_fail_longer_spell(self):
        self.db.execute("""UPDATE stock_bars SET close_price=0.1000,
                adjusted_close=CASE WHEN session='2023-12-29' THEN 10
                WHEN session='2024-01-02' THEN 10.007 ELSE 10.014 END WHERE code='FNGR';
            UPDATE stock_bars SET adjusted_close=0.1000,
                close_price=IF(session='2023-12-29',10,10.007) WHERE code='MOB';
            UPDATE stock_bars SET adjusted_close=15 WHERE code='JTAI' AND session='2024-01-03'""")
        report=self.run_report()
        self.assertEqual(report["totals"]["unexplained"],5)
        self.assertEqual(report["classifications"],dict(ordinary_raw=2,ordinary_adjusted=1,
                                                        ordinary_incompatible=2))
        self.assertEqual(report["focus"]["FNGR"]["ordinary_by_spell_fit"],{"incompatible":2})
        self.assertEqual(report["focus"]["MOB"]["ordinary_by_spell_fit"],{"adjusted":1})
        self.assertEqual(report["largest_contributors"][0]["code"],"FNGR")
        self.assertFalse(report["research_authorized"])

    def test_actions_and_invalid_basis(self):
        self.db.execute("""UPDATE receipts SET source_rows=1,intake_state='STORED',issues='{}'
            WHERE id IN (1,4,5);
            INSERT INTO splits VALUES (4,0,'2024-01-03','2/1');
            INSERT INTO distributions VALUES
                (1,0,'2024-01-03','USD',12,12,'2023-12-22','2024-01-04','2024-01-30','Quarterly'),
                (5,0,'2024-01-03','USD',1,1,'2023-12-22','2024-01-04','2024-01-30','Quarterly')""")
        report=self.run_report()
        self.assertEqual(report["classifications"],dict(invalid_basis=1,split_day=1,cash_other=1))
        self.assertEqual(report["totals"]["waived"],0)
        self.db.execute("UPDATE stock_action_exceptions SET residual_bp=10 WHERE code='MOB'")
        with self.assertRaisesRegex(ValueError,"match"):
            residuals.investigate(self.db)
