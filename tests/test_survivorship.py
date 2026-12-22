from unittest import TestCase
from unittest.mock import patch

import duckdb
import numpy as np

from quantlab import survivorship as audit


class AttritionTests(TestCase):
    def test_no_duplicate_or_stale_bars(self):
        db = self.enterContext(duckdb.connect())
        db.execute("""
            CREATE TABLE receipts(id int, code varchar, market varchar, kind varchar);
            INSERT INTO receipts VALUES (1,'ABC','US','eod'),(2,'ABC','CA','eod');
            CREATE TABLE prices(id int,session date,low int,open_price int,high int,close_price int,
                                adjusted_close int, volume int);
            INSERT INTO prices VALUES
            (1,'2024-01-02',1,2,3,2,2,100),(1,'2024-01-03',1,2,3,2,2,10),
            (1,'2024-01-03',1,2,3,2,2,20),(1,'2024-01-04',1,2,3,2,2,0),
            (1,'2024-01-05',1,2,3,4,2,1),(2,'2024-01-08',1,2,3,2,2,10);
        """)
        days = ["2024-01-02","2024-01-03","2024-01-04","2024-01-05","2024-01-08"]
        observed, valid = audit._bars(db,["ABC","DEF"],days)
        np.testing.assert_array_equal(observed,[[1,1,1,1,0],[0]*5])
        np.testing.assert_array_equal(valid,[[1,0,0,0,0],[0]*5])

    def test_entry_uses_no_later_information(self):
        observed = np.array([[1,1,1,1,1],[1,1,1,0,0],[1,1,1,1,1],
                             [1,1,1,1,1],[0,1,1,1,1],[1,1,1,1,1]],dtype=bool)
        valid = observed.copy()
        valid[2,3] = valid[3,2] = False
        days = list("abcde")
        rows = [dict(code=x,population="delisted",isin=None) for x in "ABCDEF"]
        packet = dict(days=days,window={},symbols=["A"],instruments=[])
        with patch.object(audit.rotation_dates,"entry",return_value="c"):
            result = audit._window(packet,rows,observed,valid)
        group = result["by_population"]["delisted"]
        self.assertEqual(group["prior_complete"],5)
        self.assertEqual(group["entry_priced"],4)
        self.assertEqual(group["retention_rate"],.25)
        for stage in ["no_entry_history","invalid_entry","ends_early","other_price_gap",
                      "complete_not_qualified","complete_qualified"]:
            self.assertEqual(group["stage_"+stage],1)
        self.assertEqual(group["complete_until_early_end"],1)
        self.assertEqual(group["missing_isin"],4)
        self.assertEqual(result["records"][1]["last_observed"],"c")

    def test_zero_volume_after_final_trade(self):
        rows = [dict(code="Z", population="delisted",isin="Z")]
        packet = dict(days=list("abcd"),window={},symbols=[],instruments=[])
        with patch.object(audit.rotation_dates,"entry",return_value="b"):
            result = audit._window(packet,rows,np.ones((1,4),bool),np.array([[1,1,0,0]],bool))
        item, = result["records"]
        self.assertEqual((item["last_observed"],item["last_usable"],item["trailing_sessions"]),
                         ("d","b",2))
        self.assertEqual(item["stage"],"other_price_gap")
