"""Build KRX ETF feed-day bundles and validate privately supplied official daily JSON."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_monthly_coverage import build_paths
from quantlab.gold_repair_impact import load
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require


def bundles(paths):
    selected=set()
    remaining=dict(paths)
    while remaining:
        options=set(batch-selected for batch in remaining.values())
        def score(dates):
            n=sum((batch-selected)<=dates for batch in remaining.values())
            return (-n/len(dates),-n,sorted(dates))
        dates=min(options,key=score)
        selected.update(dates)
        covered=sorted(k for k,v in remaining.items() if v<=selected)
        for k in covered:
            del remaining[k]
        yield dict(dates=sorted(dates),paths=covered,cumulative_days=len(selected),
                   cumulative_paths=len(paths)-len(remaining))


def parse(raw,day):
    rows=json.loads(raw)["OutBlock_1"]
    require(isinstance(rows,list) and rows,"Empty ETF response")
    quotes={}
    for row in rows:
        code=row["ISU_CD"]
        require(re.fullmatch("[0-9A-Z]{6}",code) and code not in quotes and
                row["BAS_DD"]==day.replace("-",""),"Wrong date or duplicate code")
        quotes[code]=None
        vals=[str(row[k]) for k in ("TDD_OPNPRC","TDD_HGPRC","TDD_LWPRC","TDD_CLSPRC","ACC_TRDVOL")]
        if all(re.fullmatch("[0-9]+",v) for v in vals):
            op,high,low,close,volume=map(int,vals)
            if volume>0 and 0<low<=min(op,close)<=max(op,close)<=high:
                quotes[code]=close
    return quotes


def run(root,folder,out):
    meta=load(root/"execution.json",PARENT)
    checked(root/"gold.parquet",meta["signals"])
    scope=meta["markets"]["KO"]
    checked(root/"KO.parquet",scope["sha256"])
    days=scope["days"]
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_parquet(str(root/"KO.parquet")).create_view("tape")
        build_paths(db,"KO",scope)
        rows=db.sql("""select id,k,code,isin,list(i order by i)
            from gaps join gold using(id,k)
            where market='KO' and asset_class='ETF' and currency='KRW'
            group by id,k,code,isin having bool_and(role='holding')""").fetchall()
    paths={(key,days[k],code,isin):frozenset(days[j] for i in indices for j in (i-1,i,i+1))
           for key,k,code,isin,indices in rows}
    plan=list(bundles(paths))
    dates=[d for batch in plan for d in batch["dates"]]
    require(len(dates)==len(set(dates)) and len(paths)==len(rows),"Ambiguous batch")
    evidence={}
    available={}
    for day in dates:
        file=folder/(day+".json")
        if not file.exists():
            continue
        require(not file.is_symlink() and file.is_file() and file.stat().st_size<=16000000,"Invalid input")
        raw=file.read_bytes()
        available[day]=parse(raw,day)
        evidence[day]=sha256(raw).hexdigest()
    complete=sum(all(available.get(d,{}).get(k[2]) for d in batch) for k,batch in paths.items())
    with out.open("x") as stream:
        json.dump(dict(source=PARENT,feed="ETF",plan=plan,received=evidence,
                       quote_sets=complete,promotions=0),stream,allow_nan=False)
    print(len(paths),len(dates),len(available),complete)
    print([(b["dates"],len(b["paths"])) for b in plan[:5]])


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
