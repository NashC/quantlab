import tempfile
import unittest
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from quantlab.stock_gold import grade,peers,diagnose


class StockGold(unittest.TestCase):
    def test_no_identity_or_trade_bypass(self):
        x=np.ones((6,7),dtype=bool)
        x[-1]=False
        for i in range(6):
            x[i,i]=not x[i,i]
        self.assertEqual(grade(*x).tolist(),["Bronze","Bronze","Silver","Silver","Bronze","Silver","Gold"])

    def test_match_uses_only_prior_closes_and_rechecks_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            w=pd.DataFrame(dict(id=[1,2,3],k=63,fingerprint=42))
            b=pd.DataFrame(dict(id=np.repeat([1,2,3],64),i=np.tile(np.arange(64),3)))
            b["px"]=b.i+1
            b.loc[127,"px"]=500
            b.loc[128,"px"]=501
            a=pd.DataFrame(dict(id=[1]*4+[2]*3,i=[1,2,3,63,1,2,3],amount=[1]*4+[2]*3,
                               events=1,kind="cash",wrong_unit=False))
            for name,t in [("window-0",w),("bars-0",b),("actions",a)]:
                duckdb.from_df(t).write_parquet(str(out/(name+".parquet")))
            pd.DataFrame(dict(id=[1,2,3],code=list("ABC"))).to_csv(out/"directory.csv",index=False)
            peers(out)
            diagnose(out)
            y=pd.read_csv(out/"US_CASH_PEERS.csv")
            self.assertEqual(len(y),1)
            self.assertTrue(y.scale.item())
            self.assertEqual(y.one_side.item(),0)
