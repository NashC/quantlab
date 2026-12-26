"""Independently reproduce each monthly inventory cell from raw frozen columns."""
import json
from pathlib import Path
import sys

import duckdb
import pandas as pd

from quantlab.gold_inventory import inventory


root=Path(sys.argv[1])
meta=json.loads((root/"execution.json").read_bytes())
report=inventory(root)
assert not report["absent"]
with duckdb.connect(config={"threads":2}) as db:
    for m in report["markets"]:
        market=m["market"]
        days=meta["markets"][market]["days"]
        frame=db.read_parquet(str(root/"gold.parquet")).filter("market='"+market+"'").df()
        frame["month"]=frame["fill"].dt.strftime("%Y-%m")
        assert not frame.duplicated(["id","month"]).any()
        assert frame["signal"].dt.strftime("%Y-%m-%d").eq(frame.k.map(lambda k:days[k-1])).all()
        assert frame["fill"].dt.strftime("%Y-%m-%d").eq(frame.k.map(lambda k:days[k])).all()
        mask=(frame.cash_flag=="") & (frame["isin"].str.len()==12) & (frame.isin_lines==1)
        frame["eligible"]=mask.fillna(False)
        assert frame.id.nunique()==m["listings"]
        assert frame[frame.eligible].id.nunique()==m["eligible_listings"]
        ks=",".join(str(int(i)) for i in frame.k.unique())
        prices=db.read_parquet(str(root/(market+".parquet"))).filter("i in ("+ks+")").project("id,i,px").df()
        assert not prices.duplicated(["id","i"]).any()
        available=pd.MultiIndex.from_frame(prices.loc[(prices.px>0)&(prices.px<float("inf")),["id","i"]])
        frame["priced"]=frame.eligible & pd.MultiIndex.from_frame(frame[["id","k"]]).isin(available)
        frame["cash"]=frame.cash_flag!=""
        frame["identity"]=~frame.cash & (frame["isin"].fillna("").str.strip().str.len()!=12)
        frame["multiple"]=~frame.cash & ~frame.identity & ~frame.eligible
        frame["flat"]=frame.eligible & (frame.volatility_63==0)
        frame["missing"]=frame.eligible & ~frame.priced
        expected=frame.groupby(["asset_class","currency","month"]).agg(
            observed=("id","size"),eligible=("eligible","sum"),priced=("priced","sum"),
            cash=("cash","sum"),identity=("identity","sum"),multiple=("multiple","sum"),
            flat=("flat","sum"),missing=("missing","sum"))
        assert len(expected)==len(m["months"])
        for row in m["months"]:
            assert list(expected.loc[row["asset"],row["currency"],row["month"]])==[
                row[k] for k in expected.columns]
print("All market, asset, currency and month counts matched",report["totals"])
