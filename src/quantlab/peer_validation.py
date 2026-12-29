"""Corroborate close matches with original OHLCV receipts. Never splice or infer an ISIN."""
from contextlib import closing
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from quantlab.historical_peers import inc, rotation_dates, checked, json_bytes, publish, require, snap, export
from quantlab.normalization_review import dates,h

PEERS="1414395359b1b6088e9bf2582052da09ecafd48e5ad55a401b32816669fd112e"


def compare(a,b):
    both=(a[:,4]>0)&(b[:,4]>0)
    ohlc=both & (a[:,:4]==b[:,:4]).all(axis=1)
    volume=both & (a[:,4]==b[:,4])
    return int(ohlc.sum()),int(volume.sum()),int((ohlc&volume).sum())


def relative_days(a,b):
    """Require agreement within both half a cent and 5 bp of the smaller quote."""
    both=(a[:,4]>0)&(b[:,4]>0)
    tolerance=np.minimum(.005,.0005*np.minimum(a[:,3],b[:,3]))
    return int((both & (np.abs(a[:,3]-b[:,3])<=tolerance+1e-11)).sum())


def run(base,root):
    checked(base/"peers-v1",PEERS)
    days=rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    index={day:i for i,day in enumerate(days)}
    extra=[(base/"chain-v5"/f"part-{i:06d}",p) for i,p in enumerate(inc.ADDITIONAL)]
    previous=None if (base/"incremental-v3").exists() else inc.shipped(base)+extra
    with inc.connect(base,previous) as db,closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as src:
        db.read_parquet(str(base/"peers-v1/peers.parquet")).create_view("leads")
        feeds=db.execute("""SELECT id,code,price_hash,source_rows FROM instruments WHERE id IN (
            SELECT id FROM leads UNION SELECT other FROM leads) ORDER BY id""").fetchall()
        marks={}
        for rid,code,pin,n in feeds:
            job,blob=src.execute("SELECT job,original_zlib FROM responses WHERE rowid=?",[rid]).fetchone()
            data=json.loads(h.inflate(blob,pin))
            require(job=="eod US "+code and len(data)==n,"Mismatched price history")
            x=np.full((len(days),5),np.nan)
            seen=set()
            for row in data:
                i=index.get(row.get("date"))
                if i is None:
                    continue
                if i in seen:
                    x[i]=np.nan
                    continue
                seen.add(i)
                try:
                    values=[float(row[k]) for k in ("open","high","low","close","volume")]
                except (ValueError,TypeError,KeyError,OverflowError):
                    continue
                op,hi,lo,p,v=values
                if 0<lo<=min(op,p)<=max(op,p)<=hi and v>0:
                    x[i]=values
            marks[rid]=x
        rows=[]
        for a,b,day,start in db.execute("SELECT id,other,signal,window_start FROM leads").fetchall():
            end=index[day]+1
            require(days[end-63]==start,"Incorrect evidence window")
            x,y=marks[a][end-63:end],marks[b][end-63:end]
            rows.append((a,b,day,*compare(x,y),relative_days(x,y)))
        db.register("raw",pd.DataFrame(rows,columns=["id","other","signal","ohlc","volume","ohlcv","relative_days"]))
        db.execute("""CREATE TEMP TABLE verified AS SELECT l.*,ohlc,volume,ohlcv,relative_days,
             CASE WHEN relative_days<60 THEN 'absolute_only'
                  WHEN action_dates>matching_actions THEN 'action_difference'
                  WHEN ohlcv>=60 THEN 'ohlcv_match'
                  WHEN ohlc>=60 THEN 'ohlc_match'
                  WHEN action_dates>0 THEN 'action_match'
                  ELSE 'close_only' END finding
             FROM leads l JOIN raw USING(id,other,signal)""")
        require(db.execute("SELECT count(*)=21459 AND count(DISTINCT (id,other,signal))=21459 FROM verified").fetchone()[0],
                "Wrong peer scope")
        export(db,"SELECT * FROM verified ORDER BY signal,code,peer",root/"verified.parquet")
        counts=dict(db.execute("SELECT finding,count(*) FROM verified GROUP BY 1").fetchall())
        print(len(feeds),counts)
        (root/"summary.json").write_bytes(json_bytes(dict(parent=PEERS,counts=counts,receipts=len(feeds),
            certified=False,files={"verified.parquet":snap.sha(root/"verified.parquet")})))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,root))
