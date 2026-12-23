from fractions import Fraction as F
import json
from unittest import TestCase

import duckdb

from quantlab import stock_archive_actions, stock_break_review as breaks, stock_residuals, world_database


class BreakReviewTests(TestCase):
    def setUp(self):
        self.db=self.enterContext(duckdb.connect(":memory:"))
        self.db.execute(world_database.DDL)
        self.db.execute("CREATE TEMP TABLE stock_scope AS SELECT unnest(['JTAI','AAA','BBB']) code")
        self.db.execute("""CREATE TEMP TABLE stock_bars AS SELECT code, d::DATE AS session,
            10::DECIMAL(38,16) close_price,10::DECIMAL(38,16) adjusted_close,true AS valid
            FROM stock_scope CROSS JOIN unnest(?) t(d)""",[stock_residuals.sessions()])
        self.db.execute("""INSERT INTO receipts(id,job,kind,market,code,sha256,source_rows,intake_state,issues)
            SELECT row_number() OVER (ORDER BY code,kind),kind||' US '||code,kind,'US',code,
                repeat('a',64),0,'REVIEW','{"empty":1}' FROM stock_scope
                CROSS JOIN (VALUES ('div'),('splits')) k(kind)""")

    def report(self):
        stock_archive_actions.classify(self.db)
        previous=stock_residuals.investigate(self.db)
        result=breaks.investigate(self.db)
        self.assertEqual(result["totals"]["incompatible"],
                         previous["ordinary_by_spell_fit"].get("incompatible",0))
        json.dumps(result,allow_nan=False)
        return result

    def test_worst_ties_are_chronological(self):
        part=breaks._segment("X",["a","b","c"],[(F(1),F(a)) for a in (1,2,1)],{2:5,1:5})
        self.assertEqual(part["worst_session"],"b")

    def test_isolated_and_persistent(self):
        self.db.execute("""UPDATE stock_bars SET adjusted_close=11 WHERE
            (code='AAA' AND session='2024-02-09') OR (code='BBB' AND session>='2025-03-14')""")
        result=self.report()
        self.assertEqual(result["totals"]["listings"],2)
        self.assertEqual(result["totals"]["distinct_isolated_candidates"],1)
        self.assertEqual(result["totals"]["minimum_conflicting_marks"],1+len(
            [d for d in stock_residuals.sessions() if d>='2025-03-14']))
        self.assertEqual(result["interval_patterns"],
                         {"isolated_mark_candidate":2,"persistent_shift_candidate":1})
        self.assertEqual(result["priority_examples"][0]["isolated_marks"],["2024-02-09"])
        self.assertEqual(result["priority_examples"][1]["shift_dates"],["2025-03-14"])
        self.assertFalse(result["research_authorized"])

    def test_split_resets_segment_and_anchor(self):
        self.db.execute("""UPDATE receipts SET source_rows=1,intake_state='STORED',issues='{}'
                          WHERE code='JTAI' AND kind='splits';
            INSERT INTO splits VALUES (6,0,'2024-11-12','1/225');
            UPDATE stock_bars SET close_price=if(session<'2024-11-12',1,225),
            adjusted_close=if(session='2024-10-22',44000,45000) WHERE code='JTAI'""")
        result=self.report()
        self.assertEqual(result["totals"]["incompatible"],2)
        self.assertEqual(result["jtai"]["segments"][0]["end"],"2024-11-11")
        before,after=result["jtai"]["split_check"]["spans"]
        self.assertEqual(before["conflicting_marks"],1)
        self.assertEqual(before["flagged_intervals_touching_conflict"],2)
        self.assertEqual(after["conflicting_marks"],0)

    def test_reject_count_change_and_no_false_flags(self):
        self.assertEqual(self.report()["totals"]["incompatible"],0)
        self.db.execute("UPDATE stock_action_review SET unexplained=1")
        with self.assertRaisesRegex(ValueError,"Mismatched"):
            breaks.investigate(self.db)

    def test_compatible_neighbours_surround_incompatible_spell(self):
        intervals=[(F(1),F(2)),(F(2),F(3)),(F(3),F(4))]
        self.assertEqual(breaks._minimum_conflicts(intervals),1)
        self.assertEqual(breaks._pattern(intervals,1),("pair_consistent_only",None))
