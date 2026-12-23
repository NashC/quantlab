from decimal import Decimal as D
from unittest import TestCase

import duckdb

from quantlab import stock_long_actions as actions, stock_actions
from quantlab.world_database import DDL


def dividends(code):
    return [(ex,rec,due,"USD",D(amt).quantize(D("0.00001")),
             actions.BX_EARLY.get(ex,known or ex),"Quarterly")
            for ex,rec,due,amt,known in actions.CASH[code]]


class LongActionsTests(TestCase):
    def test_issuer_precision_and_last_unpaid_claim(self):
        rows=dividends("SPY")
        events=actions._cash("SPY",rows,"a"*64)
        self.assertEqual(events[-1]["cash_per_share"],"1.993368")
        self.assertEqual(events[-1]["known_on"],"2025-12-19")
        result=stock_actions.apply_actions({"SPY":100},0,[events[-1]],"2025-12-19")
        result=stock_actions.apply_actions({},0,[],"2025-12-31",receivables=result["receivables"])
        self.assertEqual(result["cash"],0)
        self.assertEqual(result["receivables"][0]["amount"],D("199.3368"))
        bad=list(rows)
        bad[-1]=(*rows[-1][:4],D("1.99338"),*rows[-1][5:])
        with self.assertRaises(ValueError):
            actions._cash("SPY",bad,"a"*64)

    def test_public_date_and_rejected_history(self):
        rows=dividends("BX")
        events=actions._cash("BX",rows,"b"*64)
        self.assertEqual(events[4]["known_on"],"2025-01-30")
        self.assertEqual(events[5]["known_on"],"2025-04-17")
        self.assertEqual(sum(D(e["cash_per_share"]) for e in events),D("8.14"))
        for bad in [rows[:-1],rows[1:]+[rows[-1]],rows+rows[:1],
                    [(*rows[0][:3],"EUR",*rows[0][4:])]+rows[1:]]:
            with self.assertRaises(ValueError):
                actions._cash("BX",bad,"b"*64)
        self.assertEqual(len(actions._cash("JBL",dividends("JBL"),"c"*64)),8)

    def test_recognized_split_only_and_raw_price_basis(self):
        days=actions.sessions()
        with duckdb.connect(":memory:") as db:
            db.execute(DDL)
            db.execute("""INSERT INTO listings(market,code,isin,currency)
                VALUES ('US','PANW','US6974351057','USD');
                INSERT INTO receipts(id,job,kind,market,code,sha256,source_rows,intake_state,issues)
                VALUES (1,'div US PANW','div','US','PANW',repeat('a',64),0,'REVIEW','{"empty":1}'),
                (2,'splits US PANW','splits','US','PANW',repeat('b',64),1,'STORED','{}'),
                (3,'eod US PANW','eod','US','PANW',repeat('c',64),503,'STORED','{}');
                INSERT INTO splits VALUES (2,0,'2024-12-16','2.000000/1.000000')""")
            db.execute("""INSERT INTO prices(id,session,close_price,adjusted_close)
                SELECT 3,d,if(d<'2024-12-16',200,100),100 FROM unnest(?) t(d)""",[days])
            events=actions.extract(db,["PANW"],days)
            state=stock_actions.apply_actions({"PANW":"2.5"},0,events,"2024-12-16")
            self.assertEqual(state["positions"]["PANW"],5)
            db.execute("UPDATE splits SET ordinal=1")
            with self.assertRaisesRegex(ValueError,"Incomplete"):
                actions.extract(db,["PANW"],days)
            db.execute("UPDATE splits SET ordinal=0")
            db.execute("UPDATE prices SET close_price=200 WHERE session='2024-12-16'")
            with self.assertRaisesRegex(ValueError,"basis"):
                actions.extract(db,["PANW"],days)
            db.execute("UPDATE splits SET terms='1/2'")
            with self.assertRaisesRegex(ValueError,"split"):
                actions.extract(db,["PANW"],days)
            with self.assertRaisesRegex(ValueError,"scope"):
                actions.extract(db,["PANW"],days[1:])
