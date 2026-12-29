import unittest

import duckdb
import numpy as np

from quantlab.basis_replay import prices,restrict
from quantlab.share_basis import NORMALIZE


class ShareBasisTests(unittest.TestCase):
    def test_forward_volume_and_cash(self):
        with duckdb.connect() as db:
            db.execute("""CREATE VIEW marks AS SELECT 1 AS id,n AS ordinal,p AS op,p AS hi,p AS lo,
                p AS cl,volume AS vol,1 AS scale,adj AS units,amt AS cash,amt::INT AS action,
                0 AS economic,reset_basis FROM (VALUES
                (0,10.,100.,1.,0.,false),(1,40.,25.,0.25,0.,false),
                (2,39.,30.,1.,1.,false),(3,42.,20.,1.,0.,true))
                t(n,p,volume,adj,amt,reset_basis)""")
            df=db.execute("SELECT * FROM ("+NORMALIZE+") ORDER BY ordinal").fetchdf()
            self.assertEqual(df.closing.tolist(),[10,10,9.75,42])
            self.assertEqual(df.shares.tolist(),[100,100,120,20])
            self.assertEqual(df.distribution.tolist(),[0,0,.25,0])
            self.assertEqual(df.normalized_return.iloc[1:3].tolist(),[0.,0.])
            self.assertTrue(np.isnan(df.normalized_return.iloc[3]))
            np.testing.assert_allclose(df.closing*df.shares,df.dollar_volume)

    def test_restore(self):
        data={"dollars":np.ones((4,2))}
        raw=data["dollars"].tobytes()
        with self.assertRaises(RuntimeError):
            with prices(data,["TVIX","X"],[(2,100.),(3,100.)]):
                self.assertEqual(data["dollars"][:,0].tolist(),[1,100,100,1])
                raise RuntimeError()
        self.assertEqual(data["dollars"].tobytes(),raw)
        with self.assertRaises(ValueError):
            with prices(data,["TVIX","X"],[(2,99.)]):
                self.fail()

    def test_signal_boundary(self):
        flags=np.full((255,4),9)
        flags[0,0]=flags[1,1]=flags[252,2]=flags[253,3]=10
        ids=restrict(flags,{254:np.arange(4)})
        self.assertEqual(ids[254].tolist(),[0,3])

    def test_cash_dispute_replaces_and_restores(self):
        from quantlab.cash_sensitivity import alternative
        data=dict(ret=np.array([[.09]]),vendor=np.array([[.08]]),event=np.array([[True]]))
        with alternative(data,[(0,0,.09,.08)]):
            self.assertEqual(data["ret"][0,0],.08)
        self.assertEqual(data["ret"][0,0],.09)
        with self.assertRaises(ValueError):
            with alternative(data,[(0,0,.09,.08),(0,0,.09,.08)]):
                self.fail()
        self.assertEqual(data["ret"][0,0],.09)

    def test_cash_substitution_never_wraps_or_duplicates(self):
        from quantlab.cash_sensitivity import alternative
        data=dict(ret=np.array([[.09]]),vendor=np.array([[.09]]),event=np.array([[True]]))
        cell=(0,0,.09,.09)
        for bad in [(-1,0,.09,.09),(0,-1,.09,.09),cell]:
            with self.assertRaises(ValueError):
                with alternative(data,[cell,bad]):
                    self.fail()
            self.assertEqual(data["ret"][0,0],.09)

    def test_distinct_portfolio_differences(self):
        from quantlab.basis_audit import changed_portfolios
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE orders AS SELECT * FROM (VALUES
                (1,1,'A',1.),(2,1,'A',0.6),(2,1,'B',0.4),(3,1,'A',1.))
                t(scenario,signal,code,weight)""")
            db.execute("""CREATE TABLE excluded AS SELECT * FROM (VALUES
                (1,1,'A',1.),(2,1,'A',0.5),(2,1,'B',0.5),(4,1,'B',1.))
                t(scenario,signal,code,weight)""")
            self.assertEqual(changed_portfolios(db),3)

    def test_cash_review_calendar(self):
        import pandas as pd
        from quantlab.cash_review import cells
        rows=pd.DataFrame(dict(day=["d0","d1","d2","d2"],code=["X","X","Y","X"],
                               economic=[0.,1.,2.,3.],vendor=[0.,2.,4.,6.]))
        self.assertEqual(cells(rows,["d0","d1","d2"],["X"]),[(0,0,1.,2.),(1,0,3.,6.)])

    def test_cash_review_rejects_corrupt_path(self):
        from quantlab.cash_review import verify_path
        verify_path({"wealth":11000},np.array([.1]))
        for value in [np.nan,-1,.2]:
            with self.assertRaises(ValueError):
                verify_path({"wealth":11000},np.array([value]))
