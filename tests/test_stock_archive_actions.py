from unittest import TestCase

import duckdb
from quantlab import stock_archive_actions as actions, world_database


class ArchiveActionsTests(TestCase):
    def setUp(self):
        self.db=self.enterContext(duckdb.connect(":memory:"))
        self.db.execute(world_database.DDL)
        self.db.execute("CREATE TEMP TABLE stock_scope AS SELECT unnest(['A','B','C']) code")
        self.db.execute("""CREATE TEMP TABLE stock_bars AS SELECT code, d::DATE AS session,
            100.0::DOUBLE close_price,100.0::DOUBLE adjusted_close,true AS valid
            FROM stock_scope CROSS JOIN unnest(?) t(d)""",[actions.stock_long_actions.sessions()])
        self.db.execute("""INSERT INTO receipts(id,job,kind,market,code,sha256,source_rows,intake_state,issues)
            SELECT row_number() OVER (ORDER BY code,kind),kind||' US '||code,kind,'US',code,
                repeat('a',64),0,'REVIEW','{"empty":1}' FROM stock_scope
                CROSS JOIN (VALUES ('div'),('splits')) k(kind)""")

    def rows(self):
        actions.classify(self.db,batch_size=2)
        cursor=self.db.execute("SELECT * FROM stock_action_review")
        return {r[0]:dict(zip([d[0] for d in cursor.description],r)) for r in cursor.fetchall()}

    def test_duplicate_observations_cannot_inflate_events(self):
        self.db.execute("INSERT INTO stock_bars SELECT * FROM stock_bars LIMIT 1")
        with self.assertRaisesRegex(ValueError,"Duplicate stock close"):
            self.rows()

    def test_clean_cash_split_and_jump(self):
        self.db.execute("""UPDATE receipts SET source_rows=1,intake_state='STORED',issues='{}' WHERE id IN (1,4);
            INSERT INTO distributions VALUES (1,0,'2024-01-03','USD',1,1,'2023-12-22','2024-01-04','2024-01-30','Quarterly');
            INSERT INTO splits VALUES (4,0,'2024-01-03','2/1');
            UPDATE stock_bars SET close_price=if(code='A',99,50) WHERE session>='2024-01-03'""")
        r=self.rows()
        self.assertEqual(r['A']['action_state'],'REVIEW_TERMS')
        self.assertEqual(r['B']['splits'],1)
        self.assertEqual(r['B']['unexplained'],0)
        self.assertEqual(r['C']['unexplained'],1)
        self.assertEqual(str(r['C']['first_exception']),'2024-01-03')
        self.assertFalse(any(v['research_authorized'] for v in r.values()))

    def test_overlaps_and_bad_terms(self):
        self.db.execute("""UPDATE receipts SET source_rows=1,intake_state='STORED',issues='{}' WHERE id IN (1,2,4);
            INSERT INTO distributions VALUES (1,0,'2024-01-03','USD',1,1,'2023-12-22','2024-01-04',NULL,'Quarterly');
            INSERT INTO splits VALUES (2,0,'2024-01-03','2/1'),(4,0,'2024-01-03','1/0')""")
        r=self.rows()
        self.assertEqual(r['A']['overlaps'],1)
        self.assertEqual(r['A']['missing_terms'],1)
        self.assertEqual(r['B']['missing_terms'],1)
        self.assertEqual(r['C']['action_state'],'NO_ACTIONS')
        self.assertEqual(r['C']['empty_endpoints'],2)

    def test_gaps_and_missing_receipts(self):
        self.db.execute("""DELETE FROM stock_bars WHERE code='B' AND session='2024-01-03';
            DELETE FROM receipts WHERE code='A';
            INSERT INTO rejects VALUES (5,0,'invalid')""")
        r=self.rows()
        self.assertEqual(r['A']['receipt_errors'],2)
        self.assertGreater(r['B']['missing_marks'],0)
        self.assertEqual(r['C']['receipt_errors'],1)

    def test_invalid_ordinal_malformed_flags_and_empty_scope(self):
        self.db.execute("""UPDATE receipts SET source_rows=1,intake_state='STORED',issues='{}'
                WHERE id=2;
            INSERT INTO splits VALUES (2,1,'1994-01-03','2/1');
            UPDATE receipts SET issues='invalid' WHERE id=3;
            UPDATE receipts SET source_rows=NULL WHERE id=5""")
        r=self.rows()
        self.assertEqual([row["receipt_errors"] for row in r.values()],[1,1,1])
        self.db.execute("DELETE FROM stock_scope")
        self.assertEqual(self.rows(),{})

    def test_non_session_and_duplicate_actions(self):
        self.db.execute("""UPDATE receipts SET source_rows=2,intake_state='STORED',issues='{}'
                WHERE id=2;
            INSERT INTO splits VALUES (2,0,'2024-01-06','2/1'),(2,1,'2024-01-06','2/1')""")
        result=self.rows()['A']
        self.assertEqual(result['action_state'],'UNRESOLVED')
        self.assertEqual(result['splits'],2)
        self.assertEqual(result['overlaps'],1)
        self.assertEqual(result['missing_marks'],1)
