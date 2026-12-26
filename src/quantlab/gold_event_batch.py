"""Audit quarterly US membership gaps. Results never feed trades or signals."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from decimal import Decimal, InvalidOperation
from datetime import date
import json
from math import isfinite
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

import duckdb

from quantlab.gold_event_review import DIVIDENDS, MERGER, RAW, TERMINAL, YEAR_END, require, verify_raw
from quantlab.gold_gap_replay import reconstruct
from quantlab.gold_lab import checked, schedule
from quantlab.gold_reviewed import PARENT, TAPE

PAYMENTS="e4ec2dcddb63342930afb0ad2b4c4a7604ed58c85ca1e26ce255ff96b4a5ca9b"
# Issuer documents override the archive's assumption of a single cash leg.
CONTINGENT={
    (33757,"ALDR"):("18","2.00","https://www.sec.gov/Archives/edgar/data/1206828/000119312519271317/d797829dex99a5f.htm"),
    (61013,"DOVA"):("27.5","1.50","https://www.sobi.com/en/press-releases/sobi-successfully-completes-acquisition-dova-pharmaceuticals-1744009"),
}
QUERY="""
create temp table windows as
 select id,code,k,next_k as stop from gold join periods using(k)
 where market='US' and currency='USD' and asset_class='Common Stock'
 and us_member and cash_flag='';
 create temp table needs as
 with last_bar as (select id,max(i) as final from bars semi join windows using(id) group by id),
 gaps as (select w.id,w.code,s.i,final,bool_or(s.i=w.k) as entry,
 bool_or(s.i=w.stop and s.i<(select max(next_k) from periods)) as sale
 from windows w join last_bar using(id)
 cross join lateral range(w.k,least(w.stop,final+1)+1) s(i)
 anti join tape t on t.id=w.id and t.i=s.i
 group by w.id,w.code,s.i,final)
 select g.*,b.px,b.status,b.volume,b.recovered,b.ret,t.px as prior
 from gaps g left join bars b using(id,i)
 left join tape t on t.id=g.id and t.i=g.i-1
"""


def positive(x):
    return type(x) in (int,float) and isfinite(x) and x>0


def cash_check(row):
    a=row["action"]
    if (a is None or a["kind"]!="cash" or a["events"]!=1 or a["wrong_unit"] is not False
            or a["ex_date"]!=row["day"] or row["status"]!=10 or row["recovered"] is not False
            or not positive(row["volume"])):
        return dict(result="action or bar review")
    ref=row["reference"]
    if not ref or (ref["receipt"],ref["px"],ref["prior_px"],ref["amount"],ref["day"])!=(
            a["receipt"],row["px"],row["prior"],a["amount"],row["day"]):
        return dict(result="reference mismatch")
    gross=reconstruct(row["px"],row["prior"],a["amount"],ref["vendor_return"])
    if gross is None or type(ref["ret"]) not in (int,float) or not positive(1+ref["ret"]) or abs(gross-ref["ret"])>1e-12:
        return dict(result="return review")
    known=DIVIDENDS.get((row["id"],row["day"]))
    source=known[2] if known and known[:2]==(row["code"],a["amount"]) else None
    return dict(result="external reference" if source else "internal agreement",source=source,
                amount=a["amount"],receipt=a["receipt"],gross=gross,
                difference_bp=(gross-ref["vendor_return"])*10000)


def basis_check(row):
    if (not positive(row["prior"]) or not positive(row["px"]) or row["recovered"] is not False
            or not positive(row["volume"])):
        return dict(result="unusable price anchor")
    ratio=row["px"]/row["prior"]
    if row["action_count"]:
        a=row["action"]
        if (a and a["kind"]=="split" and a["events"]==1 and a["wrong_unit"] is False
                and a["ex_date"]==row["day"] and positive(a["amount"])):
            return dict(result="split basis review",raw=ratio-1,split_factor=a["amount"],
                        split_scenario=ratio*a["amount"]-1,receipt=a["receipt"])
        return dict(result="other action review")
    if (row["id"],row["code"],row["day"],row["prior"],row["px"])==(
            51695,"CEMP","2016-01-04",155.65,28.94):
        return dict(result="prior valuation corroborated",raw=ratio-1,scenario=row["px"]/31.13-1,source=YEAR_END)
    return dict(result="unresolved move",raw=ratio-1)


def terms(records,row):
    try:
        return _terms(records,row)
    except (InvalidOperation,ValueError,TypeError):
        return dict(result="invalid terms")


def _terms(records,row):
    if not positive(row["prior"]):
        return dict(result="missing final price")
    if not records:
        return dict(result="no linked terms")
    matches=set()
    sources=set()
    for r in records:
        if (r["code"]!=row["code"] or r["last_trade"]!=row["previous"]
                or not r["panel_cik"] or not r["prior_close"]
                or Decimal(r["prior_close"])!=Decimal(str(row["prior"]))):
            return dict(result="identity or price review")
        if (row["id"]==37969 and r["code"]=="ARTG" and Decimal(r["panel_cik"])==1086195
                and r["last_trade"]=="2011-01-05" and row["prior"]==6 and r["status"]=="unresolved"):
            matches.add(("2011-01-05",Decimal("6.00")))
            sources.add(MERGER)
            continue
        if (r["status"] not in ("cash_terms","estimated") or r.get("review")
                or r.get("large_change")=="True" or not r["cik"]
                or Decimal(r["panel_cik"])!=Decimal(r["cik"]) or not r["cash"]
                or not (r["source"] or "").startswith("https://") or r.get("first") or r.get("successor")
                or r.get("second") or not r["units"] or Decimal(r["units"])!=0
                or Decimal(r.get("other") or "0")!=0):
            return dict(result="terms review")
        effective=r.get("day") or r.get("effective")
        amount=Decimal(r["cash"])
        if (not effective or date.fromisoformat(effective).isoformat()!=effective or not row["previous"]<=effective<=row["day"]
                or not amount.is_finite() or amount<=0):
            return dict(result="date or amount review")
        matches.add((effective,amount))
        sources.add(r["source"])
    if len(matches)!=1:
        return dict(result="conflicting terms")
    day,amount=matches.pop()
    contingent=CONTINGENT.get((row["id"],row["code"]))
    if contingent:
        base,maximum,url=contingent
        if amount!=Decimal(base):
            return dict(result="conflicting terms")
        return dict(result="contingent rights review",upfront=base,conditional_max=maximum,
                    sources=sorted(sources|{url}),settlement=None,available_cash=0)
    if (row["id"],row["code"])==(102098,"PCP"):
        return dict(result="closing date review",archive_date=day,issuer_date="2016-01-29",
                    sources=sorted(sources|{"https://berkshirehathaway.com/news/jan2916.pdf#page=1"}),
                    settlement=None,available_cash=0)
    return dict(result="documented claim" if MERGER in sources else "cash terms candidate",
                gross_per_share=str(amount),effective=day,sources=sorted(sources),
                settlement=None,available_cash=0)


def records(db,sql):
    result=db.sql(sql)
    return [dict(zip(result.columns,r,strict=True)) for r in result.fetchall()]


def run(package,history,out):
    verify_raw(history)
    checked(package/"execution.json",PARENT)
    scope=json.loads((package/"execution.json").read_text())["markets"]["US"]
    days=scope["days"]
    fills,end=schedule(days,dict(start=2011,end=2020,frequency="quarterly"))
    linked=defaultdict(list)
    for name,digest in [("breadth-v2/terminal.csv",TERMINAL),("breadth-v4/STOCK_PAYMENT_EVENTS.csv",PAYMENTS)]:
        checked(history/name,digest)
        with (history/name).open() as f:
            for item in csv.DictReader(f):
                linked[int(item["id"])].append(item)
    with duckdb.connect(config={"threads":2}) as db:
        for name,path,digest in [
            ("gold",package/"gold.parquet",json.loads((package/"execution.json").read_text())["signals"]),
            ("tape",package/"US.parquet",scope["sha256"]),
            ("cash",package.parent/"cash-reconciliation/sensitivity.parquet",TAPE),
            ("bars",history/"breadth-v14/bars-*.parquet",None),
            ("actions",history/"breadth-v14/actions.parquet",None)]:
            if digest:
                checked(path,digest)
            db.read_parquet(str(path)).create_view(name)
        db.execute("create table periods(k int,next_k int)")
        db.executemany("insert into periods values (?,?)",list(zip(fills,fills[1:]+[end],strict=True)))
        db.execute(QUERY)
        total,unique,n=db.sql("select count(*),count(distinct (id,k)),count(distinct k) from windows").fetchone()
        require(total==unique and n==40)
        require(not db.sql("""select 1 from windows w anti join bars b
            on w.id=b.id and w.k=b.i+1 limit 1""").fetchall())
        gaps=records(db,"select * from needs order by i,id")
        require(len(gaps)==len({(r["id"],r["i"]) for r in gaps}))
        actions=defaultdict(list)
        for a in records(db,"select * from actions semi join needs using(id,i)"):
            a["ex_date"]=str(a["ex_date"])
            actions[a["id"],a["i"]].append(a)
        refs={}
        for c in records(db,"select *,ex_date::date as day from cash semi join needs using(id,i) where market='US'"):
            key=c["id"],c["i"]
            require(key not in refs)
            c["day"]=str(c["day"])
            refs[key]=c
    for r in gaps:
        key=r["id"],r["i"]
        acts=actions[key]
        r.update(day=days[r["i"]],previous=days[r["i"]-1],action_count=len(acts),
                 action=acts[0] if len(acts)==1 else None,reference=refs.get(key),
                 has_cash=any(a["kind"]=="cash" for a in acts),has_split=any(a["kind"]=="split" for a in acts))
    def batch(kind):
        data=[]
        for r in gaps:
            terminal=r["i"]>r["final"]
            if kind=="dividends" and (r["has_cash"] or r["status"]==10):
                finding=cash_check(r)
            elif kind=="basis" and (r["has_split"] or r["status"] in (12,13)):
                finding=basis_check(r)
            elif kind=="exits" and terminal:
                finding=terms(linked[r["id"]],r)
            else:
                continue
            data.append(dict(id=r["id"],code=r["code"],day=r["day"],prior=r["prior"],close=r["px"],
                             entry=r["entry"],sale=r["sale"],trade_required=r["entry"] or r["sale"],**finding))
        return kind,data
    with ThreadPoolExecutor(max_workers=3) as pool:
        sections=dict(pool.map(batch,["dividends","basis","exits"]))
    covered={(r["id"],r["day"]) for data in sections.values() for r in data}
    overlaps=Counter((r["id"],r["day"]) for rows in sections.values() for r in rows)
    summary={k:dict(Counter(r["result"] for r in rows)) for k,rows in sections.items()}
    report=dict(snapshot=PARENT,raw=RAW,execution_authorized=False,quarters=n,listing_quarters=total,
                overlap_keys=sum(n>1 for n in overlaps.values()),gaps=len(gaps),distinct_reviewed=len(covered),summary=summary,**sections)
    report["other"]=[{k:r[k] for k in ("id","code","day","status","entry","sale")}
                     for r in gaps if (r["id"],r["day"]) not in covered]
    out.mkdir(mode=0o700,exist_ok=True)
    payload=json.dumps(report,allow_nan=False,indent=2)
    with NamedTemporaryFile("w",dir=out,delete=False) as f:
        f.write(payload)
    Path(f.name).replace(out/"batch.json")
    print(total,len(gaps),len(covered),summary)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
