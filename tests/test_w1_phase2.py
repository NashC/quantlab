import unittest
from collections import Counter
from pathlib import Path
import importlib.util
import duckdb
import numpy as np
import pandas as pd

from quantlab.gold_rebuild import scoped
from quantlab.volume_basis import _unique_events

spec = importlib.util.spec_from_file_location("phase2", Path(__file__).resolve().parents[1]/"scripts/w1_replay/phase2.py")
phase2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phase2)


class PhaseTwoTests(unittest.TestCase):
    def test_duplicate_term_dates(self):
        with self.assertRaises(ValueError):
            _unique_events([("2016-02-01","2/1")]*2)

    def test_bad_identifier_is_held_even_with_fallback(self):
        with duckdb.connect() as db:
            db.execute("""create table listings as select 1 id,'US' market,'USD' currency,
                'TEST' code,'????????????' isin,date '2020-01-02' as fill""")
            self.assertEqual(db.sql(scoped("listings",True)).project("isin_lines").fetchone(),(0,))

    def test_conditional_reconstruction(self):
        days=["2018-01-02","2018-01-03"]
        b=pd.DataFrame(dict(id=[1,1],i=[0,1],px=[100.,47.],adj=[100.,100.],volume=10.,
                            recovered=False,unmatched=False,status=[9,5],ret=[0.,np.nan]))
        rows=[["div",1,"USD"],["div",2,"USD"],["splits","2/1",None]]
        actions={1:("USD",{days[1]:rows},[days[1]])}
        def check():
            return phase2.repair(b,days,actions,Counter()).tolist()
        self.assertEqual(check(),[False,True])
        self.assertEqual(b.ret[1],0.)
        rows[0][-1]="CAD"
        self.assertEqual(check(),[False,False])
        rows.clear()
        b.loc[1,["status","px","adj","ret"]]=[13,17.,17.,-.83]
        self.assertEqual(check(),[False,True])
        b.loc[1,"adj"]=18.
        self.assertEqual(check(),[False,False])
        b.loc[1,["status","adj","ret"]]=[4,17.,np.nan]
        self.assertEqual(check(),[False,True])
        b.loc[0,"volume"]=0.
        self.assertEqual(check(),[False,False])
