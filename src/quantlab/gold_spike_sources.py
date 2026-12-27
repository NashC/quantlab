"""Bulk second-source diagnostics for extreme sessions. No trading authorizations."""
import json
import re
import sys
import time
from math import isfinite
import subprocess
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path

import duckdb

from quantlab.gold_documents import cached
from quantlab.gold_exchange_check import read
from quantlab.gold_lab import checked
from quantlab.gold_price_sources import korea
from quantlab.gold_reviewed import PARENT

EVIDENCE = "d5aa32bdb80ea645396116c6952869639bb2998cb0aa1d135a1677a621219fcc"


KOREA_CACHE = "9d6daa8f86182e56ec679d3ef8b2c328263437263b14c4237227dffc5085d5ee"


def check_cache(files):
    digest = sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    if len(files)!=43 or digest!=KOREA_CACHE:
        raise ValueError("Changed or incomplete Korean price evidence")


def compare(pair, observed):
    if len(pair)!=2 or not isfinite(observed) or any(
            x and not all(isfinite(v) for v in x) for x in pair):
        return "invalid quote"
    if any(not x or x[1]<=0 for x in pair):
        return "missing trade"
    a,b = pair[0][0],pair[1][0]
    if min(a,b)<=0:
        return "invalid quote"
    return "within 10 bp" if abs(b/a-1-observed)<=.001 else "basis review"


def build(root,evidence,b3,folder,fetch=False):
    checked(evidence,EVIDENCE)
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    folder.mkdir(mode=0o700,exist_ok=True)
    events=json.loads(evidence.read_bytes())["spikes"]
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("g")
        names={(market,k):(code,isin,unit) for market,k,code,isin,unit in db.sql("""
            select distinct market,id,code,isin,currency from g
            qualify count(distinct (code,isin,currency)) over(partition by market,id)=1""").fetchall()}
        prices = {}
        for market in ("SA","KO","KQ"):
            scope=meta["markets"][market]
            path=root/f"{market}.parquet"
            checked(path,scope["sha256"])
            keys=sorted({k for m,k,*_ in events if m==market})
            db.read_parquet(str(path)).create_view("tape",replace=True)
            for k,i,px in db.execute("""select id,i,px from tape where id in (from unnest(?))
                    qualify count(*) over(partition by id,i)=1""",[keys]).fetchall():
                prices[market,k,i]=px
    brazil=read(b3,2019,{(code,isin):k for (m,k),(code,isin,c) in names.items()
                         if m=="SA" and c=="BRL"})
    output='fetched.json' if fetch else 'replayed.json'
    hashes={}
    results=[]
    for m,k,d,move,_ in events:
        days=meta["markets"][m]["days"]
        i=days.index(d)
        if i<1 or d>"2020-12-31":
            raise ValueError("Invalid discovery date")
        code,isin,c=names[m,k]
        row=dict(market=m,id=k,code=code,isin=isin,currency=c,day=d,prior=days[i-1],
                 observed=move,status="source needed")
        results.append(row)
        if m=="SA" and d.startswith("2019"):
            pair=[brazil.get((k,x)) for x in (days[i-1],d)]
            row.update(source="B3 COTAHIST 2019",sha256=sha256(b3.read_bytes()).hexdigest())
        elif m in ("KO","KQ") and re.fullmatch("[0-9]{6}",code) and c=="KRW":
            lo,hi=days[i-1].replace("-",""),d.replace("-","")
            url=("https://api.finance.naver.com/siseJson.naver?symbol="+code+
                 "&requestType=1&startTime="+lo+"&endTime="+hi+"&timeframe=day")
            path=folder/f"{code}-{lo}-{hi}.txt"
            row["source"]=url
            if not fetch and not path.exists():
                continue
            try:
                if not path.exists():
                    time.sleep(1)
                data=cached(path,url,fetch,40000)
                row["sha256"]=sha256(data).hexdigest()
                hashes[path.name]=row["sha256"]
                quotes=korea(data)
                if any(not days[i-1]<=str(day)<=d for day in quotes):
                    raise ValueError("Outside period")
                pair=[quotes.get(date.fromisoformat(x)) for x in (days[i-1],d)]
            except subprocess.SubprocessError:
                fetch=False
                continue
            except (ValueError,TypeError,OSError):
                row["status"]="invalid source"
                continue
        else:
            continue
        closes=[prices.get((m,k,j)) for j in (i-1,i)]
        status=compare(pair,move)
        if status=="within 10 bp":
            status="both closes match" if all(x and abs(x-q[0])<1e-8 for x,q in zip(closes,pair)) else "return only"
        row.update(quotes=pair,tape_closes=closes,status=status)
    if output=="replayed.json":
        check_cache(hashes)
    print(Counter(x["status"] for x in results))
    with (folder/output).open("x") as f:
        json.dump(results,f,allow_nan=False,indent=2)


if __name__=="__main__":
    build(*map(Path,sys.argv[1:5]),fetch="--fetch" in sys.argv)
