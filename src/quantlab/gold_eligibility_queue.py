"""Dated path coverage and deduplicated Korean daily source requests. Offline only."""
from collections import Counter,defaultdict
from pathlib import Path
import json
import sys

import duckdb
from quantlab.gold_lab import checked
from quantlab.gold_monthly_coverage import build_paths
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require


def segment(market,asset):
    mapping={("KO","ETF"):"ETF",("KO","Common Stock"):"KOSPI",("KQ","Common Stock"):"KOSDAQ"}
    return mapping[market,asset]


def run(root,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    requests=defaultdict(set)
    summary=[]
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        for market,scope in sorted(meta["markets"].items()):
            checked(root/f"{market}.parquet",scope["sha256"])
            db.read_parquet(str(root/f"{market}.parquet")).create_view("tape",replace=True)
            require(db.sql("select count(*)=count(distinct (id,i)) and countif(px is null or not isfinite(px) or px<=0)=0 from tape").fetchone()[0],
                    "Invalid or duplicate strict prices")
            build_paths(db,market,scope)
            rows=db.sql("""select currency,asset_class,year(fill),count(*),countif(result='complete'),
                countif(result='entry'),countif(result='holding'),countif(result='boundary'),
                countif(result='ended') from paths group by all order by 1,2,3""").fetchall()
            for currency,asset,year,n,*counts in rows:
                require(sum(counts)==n,"Path totals disagree")
                summary.append(dict(market=market,currency=currency,asset=asset,year=year,eligible=n,
                    **dict(zip(["complete","entry","holding","boundary","ended"],counts,strict=True))))
            if market not in ("KO","KQ"):
                continue
            for k,asset,i,role in db.sql("""select g.id,u.asset_class,g.i,g.role from gaps g
                join universe u using(id,k) where role!='ended' and u.currency='KRW'""").fetchall():
                feed=segment(market,asset)
                days=scope["days"]
                for j in (i-1,i,i+1):
                    if 0<=j<len(days) and '2011-01-01'<=days[j]<='2020-12-31':
                        requests[feed,days[j]].add((k,days[i],role))
    queue=[dict(feed=s,date=d,targets=sorted(records)) for (s,d),records in sorted(requests.items())]
    with out.open("x") as stream:
        json.dump(dict(source=PARENT,groups=summary,requests=queue,promotions=0),stream)
    print(sum(x["eligible"] for x in summary),sum(x["complete"] for x in summary),
          Counter(x["feed"] for x in queue))


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
