"""Reconcile frozen first blockers against independent evidence. No fill authority."""
from collections import Counter
import csv
from datetime import date
import json
import math
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.gold_gap_replay import reconstruct

# Ex-date references reviewed separately from the archive and issuer record dates.
CASH={
    (73673,"2011-01-05"):("AXP",0.18,"https://www.slickcharts.com/symbol/AXP/dividend"),
    (78209,"2016-01-04"):("CSCO",0.21,"https://finance.yahoo.com/quote/CSCO/history/?period1=635178600&period2=1769087392"),
}


EVIDENCE={'LSE-events.csv': '505a698d746944f1a2b060db0d5140a90440ebe8a4ede0a0da51710982291b3e',
          'TO-events.csv': 'a26e0dbbe9776e58d7cf325fab38f7801993f61b36c00cb464c7133a0127d285',
          'US-events.csv': '8f875cfe834ebbe14e3c20a31b2377cd01a642e57b1d1f244aa0515c991d8964',
          'XETRA-events.csv': '52908d2f0702b0ef6ff10e44ef8bd43fb37bfdf745e79d6a8190b382c6c40c67'}


def check_bars(bars,k):
    if ([b[0] for b in bars]!=[k-1,k] or bars[0][2]!=9 or
            any(b[4] is not False or any(type(x) not in (int,float) or not math.isfinite(x)
                or x<=0 for x in (b[1],b[3])) for b in bars)):
        raise ValueError("Incomplete original bars")


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def review(package,evidence,folder,history,out):
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_bytes())
    checked(package/"gold.parquet",meta["signals"])
    cash=package.parent/"cash-reconciliation"/"sensitivity.parquet"
    checked(cash,TAPE)
    gaps=folder.parent/"gap-review.csv"
    checked(gaps,"a91653b381383b92193b0d3c0cfca433771cfd4eca9b7da55eade45bd7d3fdac")
    checked(folder/"quotes.csv","b2db463bed7457166d57f8e7cb6863919ababaedef9ab38438bd19229e1088cb")
    for name,digest in EVIDENCE.items():
        checked(evidence/name,digest)
    rows=read(gaps)
    quotes={(r["market"],r["id"],r["code"],r["day"]):r for r in read(folder/"quotes.csv")}
    for q in quotes.values():
        if q["digest"]:
            checked(folder/(q["code"]+"-"+q["day"]+".txt"),q["digest"])
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(cash)).create_view("cash")
        db.read_parquet(str(package/"gold.parquet")).create_view("signals")
        db.read_parquet(str(history/"bars-*.parquet")).create_view("bars")
        db.read_parquet(str(history/"actions.parquet")).create_view("actions")
        days=meta["markets"]["US"]["days"]
        details=[]
        for key,day in [*CASH,(51695,"2016-01-04")]:
            k=days.index(day)
            bars=db.execute("select i,px,status,volume,recovered from bars where id=? and i between ? and ? order by i",
                            [key,k-1,k]).fetchall()
            check_bars(bars,k)
            (_,prior,_,_,_),(_,px,status,_,_)=bars
            (code,),=db.execute("select distinct code from signals where id=? and market='US'",[key]).fetchall()
            item=dict(code=code,day=day,prior=prior,close=px,status=status,execution=False)
            events=db.execute("select kind,amount,wrong_unit from actions where id=? and i=?",[key,k]).fetchall()
            if (key,day) in CASH:
                symbol,amount,url=CASH[key,day]
                (vendor,),=db.execute("""select vendor_return from cash where market='US' and id=? and i=?
                    and ex_date::date=? and amount=? and prior_px=? and px=?""",[key,k,day,amount,prior,px]).fetchall()
                value=reconstruct(px,prior,amount,vendor)
                if status!=10 or code!=symbol or events!=[("cash",amount,False)] or value is None:
                    raise ValueError("Unreconciled dividend")
                item.update(source=url,amount=amount,gross=value,difference_bp=(value-vendor)*10000)
            elif events or code!="CEMP" or status!=13:
                raise ValueError("Changed discontinuity")
            else:
                if days[k-1]!="2015-12-31" or 15.43<=prior<=34.79:
                    raise ValueError("Recheck the issuer range conflict")
                item.update(raw_return=px/prior-1,prior_day=days[k-1],
                            issuer_q4_range=[15.43,34.79],finding="Prior price outside issuer range",
                            source="https://www.sec.gov/Archives/edgar/data/1461993/000119312516625012/d199753d10ka.htm")
            details.append(item)
        db.execute("create temp table evidence as select * from read_csv_auto(?,all_varchar=true)",
                   [[str(evidence/name) for name in EVIDENCE]])
        pending={r[:4]:r[4] for r in db.sql("""select market,id,code,ex_date,status
            from evidence where status in ('needs evidence','amount review')
            qualify count(*) over(partition by market,id,code,ex_date)=1""").fetchall()}
        matches=db.sql("""select e.market,e.id,e.code,e.ex_date,e.sources from evidence e
            join cash c on c.market=e.market and c.id=e.id::bigint and c.ex_date::date=e.ex_date::date
                and c.amount=e.archive_amount::double and c.receipt=e.receipt::bigint
            semi join signals s on s.market=e.market and s.id=c.id and s.code=e.code
                and s.isin=e.isin and s.currency=e.currency
            where e.status='matched' and e.sources<>'' and e.ex_date<='2020-12-31'
            qualify count(*) over(partition by e.market,e.id,e.ex_date)=1""").fetchall()
        sources={r[:4]:r[4] for r in matches}
    for row in rows:
        key=tuple(row[k] for k in ("market","id","code","day"))
        if date.fromisoformat(key[-1])>date(2020,12,31):
            raise ValueError("Reserved period")
        q=quotes.get(key)
        row["evidence"]=q["status"] if q else "cash reference" if key in sources else "unconfirmed"
        row["dividend_review"]=pending.get(key,"")
        row["source"]=q["url"] if q else sources.get(key,"")
    with (out/"holding-review.csv").open("w") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (out/"benchmark.json").write_text(json.dumps(details,indent=2,allow_nan=False))
    print(Counter(r["evidence"] for r in rows),details)


if __name__=="__main__":
    review(*map(Path,sys.argv[1:]))
