"""Recount all four pilots independently of the production path and convention code."""
from collections import Counter, defaultdict
from decimal import Decimal as D
from math import prod
from pathlib import Path
import json
import sys
import duckdb

root,history,wide,saved=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_bytes())
summary=json.loads((wide/"eligibility.json").read_bytes())
chains=json.loads((wide/"chains.json").read_bytes())["paths"]
exceptions={(k,d):quote for y in json.loads((wide/"decade.json").read_bytes())["years"].values()
            for k,d,reason,quote,_ in y["exceptions"] if reason=="strict gap with exchange trade"}
counts=defaultdict(Counter)
requests=defaultdict(set)
with duckdb.connect() as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("g")
    for market,m in meta["markets"].items():
        days=m["days"]
        first={d[:7]:i for i,d in reversed(list(enumerate(days)))}
        ends=dict(zip(sorted(first.values()),sorted(first.values())[1:]+[len(days)-1]))
        rows=db.execute("""select id,k,asset_class,currency from g where market=? and
                           length(isin)=12 and cash_flag='' and isin_lines=1""",[market]).fetchall()
        bars=defaultdict(set)
        for k,i in db.execute("select id,i from read_parquet(?)",[str(root/(market+".parquet"))]).fetchall():
            bars[k].add(i)
        for k,start,asset,currency in rows:
            stop=ends[start]
            gaps=sorted(set(range(start,stop+1))-bars[k])
            reasons=[]
            for i in gaps:
                role=("entry" if i==start else "ended" if i>m["last"][str(k)] else
                      "boundary" if i==stop else "holding")
                reasons.append(role)
                if market in ("KO","KQ") and role!="ended" and currency=="KRW":
                    feed="ETF" if asset=="ETF" else "KOSDAQ" if market=="KQ" else "KOSPI"
                    for d in days[i-1:i+2]:
                        if d>="2011-01-01":
                            requests[feed,d].add((k,days[i],role))
            counts[market,currency,asset,int(days[start][:4])][reasons[0] if gaps else "complete"]+=1
    assert len(counts)==len(summary["groups"])
    for r in summary["groups"]:
        c=counts[r["market"],r["currency"],r["asset"],r["year"]]
        assert sum(c.values())==r["eligible"] and all(r[k]==n for k,n in c.items())
    assert len(requests)==len(summary["requests"])
    for r in summary["requests"]:
        assert sorted(requests.pop((r["feed"],r["date"])))==list(map(tuple,r["targets"]))
    print("Paths",sum(sum(c.values()) for c in counts.values()),"Requests",len(summary["requests"]))
    days=meta["markets"]["SA"]["days"]
    p={(k,i):D(str(x)) for k,i,x in db.execute("select id,i,px from read_parquet(?)",[str(root/"SA.parquet")]).fetchall()}
    for row in chains:
        k=row["id"]
        assert row["candidate"]==bool(row["chains"] and all(c["moves"] for c in row["chains"]))
        for chain in row["chains"]:
            if chain["moves"]:
                a,b=[days.index(chain[x]) for x in ("start","end")]
                series=[p[k,a-1]]+[D(str(exceptions[k,d][0])) for d in days[a:b+1]]+[p[k,b+1]]
                for l,r,v in zip(series[:-1],series[1:],chain["moves"],strict=True):
                    assert abs(r/l-1-D(str(v)))<D("1e-12")
    print("Candidates",sum(r["candidate"] for r in chains))
    for row in json.loads((wide/"conventions.json").read_bytes()):
        market,k=row["market"],row["id"]
        days=meta["markets"][market]["days"]
        a,b=[days.index(row[x]) for x in ("start","end")]
        version,=db.execute("select distinct vintage from g where market=?",[market]).fetchone()
        folder=history/"breadth-v14" if market=="US" else history/f"breadth-v{version}"/market
        prices={i:(D(str(px)),D(str(adj))) for i,px,adj in db.execute(
            "select i,px,adj from read_parquet(?) where id=? and i between ? and ?",
            [str(folder/"bars-*.parquet"),k,a,b]).fetchall()}
        factors={i:1+D(str(ret)) for i,ret in db.execute("select i,ret from read_parquet(?) where id=? and i>? and i<=?",
            [str(root/f"{market}.parquet"),k,a,b]).fetchall()}
        alt=factors.copy()
        for i,cash in db.execute("select i,amount from read_parquet(?) where market=? and id=? and i>? and i<=?",
                                 [str(saved),market,k,a,b]).fetchall():
            if i not in factors:
                factors[i]=(prices[i][0]+D(str(cash)))/prices[i-1][0]
                alt[i]=prices[i][0]/(prices[i-1][0]-D(str(cash)))
        assert len(factors)==b-a
        for series,field in [(factors,"original_bp"),(alt,"residual_bp")]:
            difference=(prices[b][1]/prices[a][1]/prod(series.values())-1)*10000
            assert abs(difference-D(str(row[field])))<D("1e-7")
    print("Dividend calculations matched")
