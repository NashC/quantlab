"""Requalify held marks on the original signal population. No execution upgrades."""
import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_price_sources import korea
from quantlab.gold_reviewed import PARENT
from quantlab.gold_scan import scan


def intervals(quotes, window, bars):
    if (len(window)!=3 or not window[0]<window[1]<window[2]
            or not all(day in quotes and all(isfinite(n) and n>0 for n in quotes[day]) for day in window)):
        raise ValueError("Untraded reference")
    a,b,c=[quotes[d][0] for d in window]
    left,mid,right=bars
    if (not left or not right or left[2]!=9 or min(a,b,c)<=0
            or left[0]!=a or right[0]!=c or not all(row[3] and isfinite(row[3]) and row[3]>0 for row in (left,right))
            or any(row and (row[4] or row[5]) for row in bars)):
        raise ValueError("Unmatched neighbors")
    if any(row and (not row[1] or not isfinite(row[1]) or row[1]<=0) for row in bars):
        raise ValueError("Invalid adjustment")
    if mid is None:
        if right[2]!=3:
            raise ValueError("Unexpected gap")
    elif mid[0]!=b or mid[2]!=2 or mid[3]!=0 or right[2]!=2:
        raise ValueError("Conflicting local observation")
    if any(abs(row[1]/left[1]-row[0]/a)>1e-4 for row in bars[1:] if row):
        raise ValueError("Adjustment mismatch")
    if not (.5<b/a<2 and .5<c/b<2):
        raise ValueError("Extreme movement")
    return b/a-1,c/b-1


def candidates(history,package,folder):
    from datetime import date
    checked(package/"execution.json",PARENT)
    checked(folder/"expanded_checks.csv","b09fd2894c03790e115c06ec8215a459f80d1fc8215a6c32a3b40134ba744496")
    meta=json.loads((package/"execution.json").read_text())
    days=meta["markets"]["KO"]["days"]
    checked(package/"gold.parquet",meta["signals"])
    panel=history/"breadth-v27/KO"
    checked(panel/"all_actions.parquet","c885322b9a07dbb2460a83265006d4129c0b4894106c2e9c21de1d0d779bb598")
    files=sorted(panel.glob("bars-*.parquet"))
    manifest="".join(f"{fingerprint(p)}  {p.name}\n" for p in files)
    if sha256(manifest.encode()).hexdigest()!="4ae2e879fe37170d8e88d21f6f1b00c358952e9ccf810318906b3ef4dfd9d7d3":
        raise ValueError("Changed Korean bars")
    with duckdb.connect() as db,(folder/"expanded_checks.csv").open() as f:
        db.read_parquet(list(map(str,files)),union_by_name=True).create_view("bars")
        db.read_parquet(str(panel/"all_actions.parquet")).create_view("actions")
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        extra=dict(market="KO",id=350209,code="123310",day="2017-09-22",check="candidate only",
                   sha256="52b530dbfb722050b59214ecedf4e97cf839f5700a928e7c2d3ffc2ec751512d")
        last=dict(market="KO",id=350317,code="145670",day="2017-09-22",check="candidate only",
                  sha256="443575014ea9ca21d6bc711d82b0af5dfea7a690300222d58a89d9ee5d7ff5ce")
        for r in [*csv.DictReader(f),extra,last]:
            if r["check"]!="candidate only" or r["market"]!="KO":
                continue
            key,code,day=int(r["id"]),r["code"],r["day"]
            identity=db.execute("""select distinct id,code,isin,currency from gold
                where market='KO' and (id=? or code=?)""",[key,code]).fetchall()
            if identity!=[(key,code,{"114800":"KR7114800006","068400":"KR7068400001","123310":"KR7123310005","145670":"KR7145670006"}[code],"KRW")]:
                raise ValueError("Listing mismatch")
            i=days.index(day)
            window=list(map(date.fromisoformat,days[i-1:i+2]))
            if db.execute("select count(*) from actions where id=? and ex_date between ? and ?",
                          [key,window[0],window[-1]]).fetchone()[0]:
                raise ValueError("Overlapping action")
            path=folder/f"{code}-{day}.txt"
            checked(path,r["sha256"])
            observations=db.execute("""select i,px,adj,status,volume,recovered,unmatched
                    from bars where id=? and i between ? and ?""",[key,i-1,i+1]).fetchall()
            bars={j:fields for j,*fields in observations}
            if len(bars)!=len(observations):
                raise ValueError("Duplicate Korean bar")
            before,after=intervals(korea(path.read_bytes()),window,[bars.get(j) for j in range(i-1,i+2)])
            yield "KO",key,i,before,after


def recheck(package,baseline,out,changes):
    """Compare every rule, targeting only the exact holding intervals supplied."""
    checked(package/"execution.json",PARENT)
    checked(baseline,"a8f8d7c6e4a059211c69588b746322ee13acc04377bde2156b694bd286329a5b")
    replacements={}
    for market,key,i,a,b in changes:
        marks=replacements.setdefault(market,{})
        for j,value in ((i,a),(i+1,b)):
            if (key,j) in marks:
                raise ValueError("Overlapping supplements")
            marks[key,j]=value
    scan(package,out,supplements=replacements)
    with (out/"supplement_returns.csv").open("w") as f:
        writer=csv.writer(f)
        writer.writerow(["market","id","session_index","return"])
        for market,marks in replacements.items():
            writer.writerows((market,key,j,value) for (key,j),value in sorted(marks.items()))
    def read(path):
        with path.open() as f:
            return list(csv.DictReader(f))
    fields="market asset currency year frequency rule".split()
    with (out/"changes.csv").open("w") as f:
        w=csv.writer(f)
        w.writerow(fields+["before","first","date","after","next","day"])
        for a,b in zip(read(baseline),read(out/"supplement_trials.csv"),strict=True):
            if a["snapshot"]!=PARENT or any(a[k]!=b[k] for k in fields):
                raise ValueError("Unmatched baseline")
            if any(a[k]!=b[k] for k in ("status","id","day")):
                if a["status"]!="mark" or a["market"] not in replacements:
                    raise ValueError("Unrelated outcome changed")
                w.writerow([a[k] for k in fields]+[a["status"],a["code"],a["day"],b["status"],b["code"],b["day"]])


if __name__=="__main__":
    history,package,folder,baseline=map(Path,sys.argv[1:])
    recheck(package,baseline,folder,candidates(history,package,folder))
