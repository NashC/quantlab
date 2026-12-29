import unittest

import numpy as np

from quantlab.canonical_returns import calculate,STATUS


def run_case(p=100,a=100,*,cash=True,amount=None,wrong=False,count=1,zero=False,
             day=1,ex=1,held=False,missing=False):
    b=dict(rid=np.array([1,1]),day=np.array([0,day]),p=np.array([100.,float(p)]),
           adj=np.array([100.,float(a)]),seq=np.array([0,2 if missing else 1]),
           traded=np.array([True,not zero]),valid=np.array([True,True]),recovered=np.array([False,True]))
    events={k:np.array([] if amount is None else [v],dtype=type(v)) for k,v in
            dict(rid=1,day=ex,cash=cash,amount=float(amount or 0),events=count,wrong_unit=wrong).items()}
    sessions=np.arange(10010)[None,:]
    row=calculate(b,events,np.zeros(2,int),np.array([False,held]),sessions).iloc[1]
    return STATUS[row.status],row


class CanonicalTests(unittest.TestCase):
    def test_dividend(self):
        label,row=run_case(96,96/.95,amount=5)
        self.assertEqual(label,"cash_convention")
        self.assertAlmostEqual(row.economic,.01)
        self.assertAlmostEqual(row.vendor,96/95-1)
        self.assertTrue(row.recovered)

    def test_splits(self):
        for factor,close in [(2,50),(.1,1000)]:
            label,row=run_case(close,100,cash=False,amount=factor)
            self.assertEqual(label,"match")
            self.assertAlmostEqual(row.economic,0)

    def test_held_events(self):
        for reason,kw in [("currency",dict(wrong=True)),("action_conflict",dict(count=2)),
                          ("gap",dict(day=2)),("gap",dict(missing=True)),
                          ("action_reject",dict(held=True))]:
            label,row=run_case(amount=1,**kw)
            self.assertEqual(label,reason)
            self.assertTrue(np.isnan(row.economic) and np.isnan(row.indicative))

    def test_indicative(self):
        label,row=run_case(105,105,zero=True)
        self.assertEqual(label,"no_volume")
        self.assertTrue(np.isnan(row.economic))
        self.assertAlmostEqual(row.indicative,.05)
        self.assertTrue(np.isnan(run_case(zero=True,amount=1,wrong=True)[1].indicative))

    def test_never_smooth_large_loss(self):
        label,row=run_case(17,17)
        self.assertEqual(label,"match")
        self.assertAlmostEqual(row.economic,-.83)


class LedgerTests(unittest.TestCase):
    def test_dated_transition(self):
        import duckdb
        from quantlab.canonical_history import transition
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE mappings AS SELECT 'US' AS market,'ABC' AS code,
                'DEF' AS successor,DATE '2020-01-03' AS effective,DATE '2020-01-02' AS published,
                'dated' AS status,'s' AS security_id,'s' AS successor_security_id,'receipt' AS source""")
            self.assertIsNone(transition(db,'US','ABC','2020-01-02'))
            self.assertEqual(transition(db,'US','ABC','2020-01-03')[0],'DEF')
            db.execute("UPDATE mappings SET successor_security_id='other'")
            self.assertIsNone(transition(db,'US','ABC','2020-01-04'))

    def test_cannot_bridge_off_calendar_cash(self):
        b=dict(rid=np.array([1,1]),day=np.array([0,2]),p=np.array([100.,101.]),
               adj=np.array([100.,101.]),seq=np.array([0,1]),traded=np.ones(2,bool),
               valid=np.ones(2,bool),recovered=np.zeros(2,bool))
        cal=np.full((1,10003),-1)
        cal[0,[10000,10002]]=[0,1]
        e=dict(rid=np.array([1]),day=np.array([1]),amount=np.array([1.]),events=np.array([1]),
               cash=np.array([True]),wrong_unit=np.array([False]))
        row=calculate(b,e,np.zeros(2,int),np.zeros(2,bool),cal).iloc[1]
        self.assertEqual(STATUS[row.status],"action_conflict")
        self.assertTrue(np.isnan(row.economic))


class ReconciliationTests(unittest.TestCase):
    def test_corroboration(self):
        self.assertEqual(run_case(220,220)[0],"match")
        self.assertEqual(run_case(17,100)[0],"extreme")
        self.assertEqual(run_case(17,0)[0],"extreme")

    def test_grouped_cash_split_and_currency(self):
        import duckdb
        from quantlab.canonical_returns import aggregate
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE history AS SELECT 1 id,2 div_id,3 split_id,'USD' currency;
                CREATE TABLE distributions AS SELECT * FROM (VALUES
                (2,0,1,1,'USD'),(2,1,1,2,'USD')) t(id,ordinal,ex_date,original_amount,currency);
                CREATE TABLE splits AS SELECT 3 id,0 ordinal,1 ex_date,'2/1' terms""")
            aggregate(db,"history","actions")
            e=db.execute("SELECT id rid,ex_date AS day,kind='cash' AS cash,* FROM actions").fetchnumpy()
            self.assertEqual(e["events"][0],3)
            r=self.series(e)
            self.assertEqual(r.status[1],9)
            self.assertAlmostEqual(r.economic[1],0)
            e["wrong_unit"][0]=True
            self.assertEqual(self.series(e).status[1],6)

    def series(self,e=None,trade=True,reject=(),recovered=False):
        if e is None:
            e={k:np.array([],dtype=t) for k,t in dict(rid=int,day=int,cash=bool,events=int,
                                                        amount=float,wrong_unit=bool).items()}
        b=dict(rid=np.ones(3,int),day=np.arange(3),seq=np.arange(3),valid=np.ones(3,bool),
               p=np.array([100.,47.,110.]),adj=np.array([100.,100.,110.]),
               traded=np.array([True,trade,True]),recovered=np.array([recovered,False,False]))
        return calculate(b,e,np.zeros(2,int),np.zeros(2,bool),np.arange(10004)[None,:],reject)

    def test_resumption_and_reject_window(self):
        self.assertEqual(self.series(trade=False,recovered=True).status.tolist(),[0,2,2])
        r=self.series(trade=False)
        self.assertEqual(r.status.tolist(),[0,2,9])
        self.assertAlmostEqual(r.economic[2],.10)
        self.assertTrue(np.isnan(r.economic[1]))
        self.assertEqual(self.series(trade=False,reject=[110001]).status.tolist(),[0,4,2])
        self.assertEqual(self.series(reject=[110001]).status.tolist(),[0,4,13])

    def test_ordinal_receipt_and_undated_fallback(self):
        import duckdb, sqlite3
        from unittest.mock import patch
        from quantlab import canonical_returns as cr
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE history AS SELECT 1 id,2 div_id,3 split_id,
                'digest' div_hash,'other' split_hash,1 action_rejects;
                CREATE TABLE rejects AS SELECT 2 id,1 ordinal""")
            for day,expected in [("1970-01-02",[110001]),("unknown",[])]:
                raw=sqlite3.connect(":memory:")
                raw.execute("create table responses(original_zlib blob)")
                raw.execute("insert into responses(rowid,original_zlib) values (2,?)",(b"bytes",))
                held=np.array([False,True])
                with patch.object(cr.h,"connection",return_value=raw),patch.object(
                        cr.h,"original",return_value=[{},{"date":day}]) as read:
                    self.assertEqual(cr.dated_rejects(db,"history",held).tolist(),expected)
                    read.assert_called_once_with(b"bytes","digest")
                    self.assertEqual(held[1],not expected)
