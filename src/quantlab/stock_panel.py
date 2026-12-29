"""Monthly as-observed price screens, with retrospective directory tags kept separate."""
from quantlab import volume_basis
from pathlib import Path
import sys
import duckdb
import numpy as np
import pandas as pd
from quantlab.stock_history import FIRST,LAST,xnys


def calendar():
    days=xnys(FIRST,LAST).sessions_in_range(FIRST,LAST).tz_localize(None)
    fills=np.flatnonzero((days.year>=2011)&(days.month!=np.roll(days.month,1)))
    return days,fills


def build(folder):
    days,fills=calendar()
    directory=pd.read_csv(folder/"directory.csv",keep_default_na=False)
    directory["id"]=pd.to_numeric(directory.id)
    rows=[]
    inventory=[]
    with duckdb.connect(config={"threads":2}) as db:
        for part in sorted(folder.glob("bars-*.parquet")):
            x=db.read_parquet(str(part)).order("id,i").df()
            if x.empty:
                continue
            ids,idx=np.unique(x.id.to_numpy(),return_inverse=True)
            k=x.i.to_numpy()
            if x.duplicated(["id","i"]).any():
                raise ValueError("Duplicate bars")
            shape=len(ids),len(days)
            ret=np.full(shape,np.nan)
            px=np.full(shape,np.nan)
            value=np.full(shape,np.nan)
            ret[idx,k]=x.ret
            px[idx,k]=x.px
            value[idx,k]=x.px*volume_basis.traded(x,days)
            inventory.append(x.groupby("id").i.agg(["min","max","count"]))
            for i in fills:
                j=np.flatnonzero(px[:,i-1]>0)
                past=ret[j,i-252:i]
                dollars=value[j,i-63:i]
                traded=(np.isfinite(dollars)&(dollars>0)).all(axis=1)
                good=np.isfinite(past).all(axis=1)
                rows.append(pd.DataFrame(dict(id=ids[j],signal=days[i-1],fill=days[i],
                    close=px[j,i-1],clean=good,traded=traded,adv=dollars.mean(axis=1),
                    momentum=np.log1p(past[:,:-21]).sum(axis=1),
                    lowvol=-past[:,-126:].std(axis=1),reversal=-past[:,-21:].sum(axis=1))))
            del px,ret,value,x
        obs=pd.concat(inventory).reset_index()
        for field in ["min","max"]:
            obs[field]=days[obs[field].to_numpy()]
        full=directory.merge(obs,on="id",how="left",validate="many_to_one")
        full.to_csv(folder/"inventory.csv",index=False)
        panel=pd.concat(rows,ignore_index=True).merge(directory.dropna(subset=["id"])[["id","code","population","venue",
                "identity_status","reason","currency","listing_id"]],on="id",validate="many_to_one")
        panel["price_screen"]=(panel.clean & panel.traded & (panel.close>=5) & (panel.adv>=5e6)
                               & panel.venue.isin(["NYSE","NASDAQ"]) & panel.currency.eq("USD"))
        panel["eligible"]=panel.price_screen & panel.identity_status.ne("quarantine")
        panel["extended"]=panel.price_screen & (panel.eligible | panel.reason.eq("missing_isin"))
        db.register("panel",panel)
        db.sql("from panel order by signal,code").write_parquet(str(folder/"membership.parquet"))
        counts=panel.groupby(["signal","population"]).agg(quoted=("id","size"),
            screened=("price_screen","sum"),eligible=("eligible","sum"),extended=("extended","sum"))
        counts.to_csv(folder/"coverage.csv")
        print(counts.groupby("population").sum())
        print(panel.groupby("population").apply(lambda g:g[g.eligible].id.nunique(),include_groups=False))
        print(counts.iloc[[0,1,-2,-1]])


if __name__=="__main__":
    build(Path(sys.argv[1]))
