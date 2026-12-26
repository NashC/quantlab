"""Frozen event diagnostics. Never update the trading tape or grant a fill."""
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date
from decimal import Decimal
import json
from hashlib import sha256
from tempfile import NamedTemporaryFile
from pathlib import Path
import sys

import duckdb

from quantlab.gold_gap_replay import reconstruct
from quantlab.gold_holding_audit import CASH, check_bars
from quantlab.gold_lab import checked, fingerprint, schedule, targets
from quantlab.gold_member_screen import plans
from quantlab.gold_reviewed import PARENT, TAPE

RAW="f4953e9eb6ec165055bed0f115b68800a46c9bb2eedf071aaae53d3203ea8278"
YEAR_END="https://erscontent.deutsche-boerse.com/erscontentXML/bericht?datei=1206010&id=20154&isin=CH0038389992&language=EN#page=19"
MERGER="https://www.sec.gov/Archives/edgar/data/1086195/000095012311000543/b83864e8vk.htm"
TERMINAL="c91d7dfbeb3a90fa7ec2ea27f69701a058094b190b8ec787b51cb8537604b938"
DIVIDENDS={**CASH,(88535,"2011-01-14"):("LOW",0.11,"https://www.slickcharts.com/symbol/LOW/dividend")}


def require(ok):
    if not ok:
        raise ValueError("Event evidence mismatch")


def verify_raw(history):
    root=history/"breadth-v14"
    files=sorted([root/"actions.parquet",*root.glob("bars-*.parquet")])
    digest=sha256("".join(f"{p.name}:{fingerprint(p)}\n" for p in files).encode()).hexdigest()
    require(digest==RAW)


def pair(db,key,k,code):
    require(db.execute("""select distinct code,currency,asset_class from signals
        where market='US' and id=?""",[key]).fetchall()==[(code,"USD","Common Stock")])
    bars=db.execute("""select i,px,status,volume,recovered from bars
        where id=? and i between ? and ? order by i""",[key,k-1,k]).fetchall()
    check_bars(bars,k)
    require(db.execute("select px from tape where id=? and i=?",[key,k-1]).fetchall()==[(bars[0][1],)])
    require(not db.execute("select 1 from tape where id=? and i=?",[key,k]).fetchall())
    return bars[0][1],bars[1][1],bars[1][2]


def basis(db,days,history):
    k=days.index("2016-01-04")
    prior,px,status=pair(db,51695,k,"CEMP")
    require(days[k-1]=="2015-12-31" and status==13 and prior==155.65 and px==28.94)
    require(not db.execute("select 1 from actions where id=51695 and (i=? or ex_date=?)",
                           [k,days[k]]).fetchall())
    reference=Decimal("31.13")
    require(Decimal(str(prior))==5*reference)
    return dict(id=51695,code="CEMP",following_day=days[k],factor=5,day=days[k-1],archive=prior,reference=str(reference),
                following=px,raw_return=px/prior-1,scenario_return=float(Decimal(str(px))/reference-1),
                source=YEAR_END,scope="One prior valuation only. Following close and earlier basis unverified.")


def dividends(db,days,history):
    out=[]
    for (key,day),(code,amount,url) in sorted(DIVIDENDS.items()):
        i=days.index(day)
        prior,px,status=pair(db,key,i,code)
        require(status==10)
        records=db.execute("""select i,ex_date,events,kind,wrong_unit,amount,receipt from actions
            where id=? and (i=? or ex_date=?)""",[key,i,day]).fetchall()
        require(len(records)==1 and records[0][:6]==(i,date.fromisoformat(day),1,"cash",False,amount))
        receipt=records[0][-1]
        (vendor,stored),=db.execute("""select vendor_return,ret from cash where market='US'
            and id=? and i=? and receipt=? and ex_date::date=? and amount=? and px=? and prior_px=?""",
            [key,i,receipt,day,amount,px,prior]).fetchall()
        gross=reconstruct(px,prior,amount,vendor)
        require(gross is not None and abs(gross-stored)<1e-12)
        out.append(dict(id=key,code=code,day=day,prior=prior,close=px,amount=amount,
                        receipt=receipt,gross=gross,vendor=vendor,difference_bp=10000*(gross-vendor),source=url))
    return out


def entitlement(shares,effective,asof,paid=None):
    """Gross USD. Count the claim or the settled cash exactly once."""
    require(isinstance(shares,Decimal) and shares.is_finite() and shares>0)
    require(type(effective) is date and type(asof) is date and (paid is None or type(paid) is date))
    require(effective<=asof<=date(2020,12,31) and (paid is None or effective<=paid<=asof))
    value=shares*Decimal("6.00")
    zero=Decimal(0)
    return (value,zero) if paid is None else (zero,value)


def exits(db,days,history):
    terminal=history/"breadth-v2/terminal.csv"
    checked(terminal,TERMINAL)
    with terminal.open() as f:
        item,=[r for r in csv.DictReader(f) if r["id"]=="37969"]
    require(item["code"]=="ARTG" and Decimal(item["panel_cik"])==1086195
            and item["population"]=="delisted" and item["last_trade"]=="2011-01-05")
    k=days.index(item["last_trade"])
    require(db.sql("select i,px from tape where id=37969 order by i desc limit 1").fetchall()==[(k,6.)])
    require(db.sql("select max(i) from bars where id=37969").fetchone()==(k,))
    require(db.sql("select distinct code,currency,asset_class from signals where market='US' and id=37969").fetchall()
            ==[("ARTG","USD","Common Stock")])
    # ARTG merger 8-K, Item 2.01. Effective date is a separate fact from last trade.
    effective=date(2011,1,5)
    claim,cash=entitlement(Decimal(1),effective,date.fromisoformat(days[k+1]))
    return dict(id=37969,code="ARTG",last_trade=item["last_trade"],effective=str(effective),asof=days[k+1],last_price=6,
                receivable_per_share=str(claim),available_cash_per_share=str(cash),
                settlement=None,source=MERGER)


def classify(key,day,trade,events):
    # A reconstructed return cannot license an opening or closing trade.
    if any(x["id"]==key and x["day"]==day for x in events["dividends"]):
        return "trade required" if trade else "gross dividend scenario"
    if key==37969 and day>=events["exits"]["asof"]:
        return "unsettled receivable"
    if key==51695 and day=="2016-01-04":
        return "price basis review"
    return "strict gap"


def opening_quarters(package,scope,events):
    """Count concurrent control gaps, without stopping at the first security."""
    days=scope["days"]
    groups=[]
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        db.read_parquet(str(package/"US.parquet")).create_view("tape")
        for p in plans():
            if p["rule"]!="momentum_63" or p["end"]-p["start"]!=4:
                continue
            fills,_=schedule(days,p)
            first,last=fills[:2]
            targets(db,p,days,[first])
            missing=db.execute("""select c.id,c.code,min(d.i) from candidates c
                cross join range(?,?) d(i) anti join tape t on t.id=c.id and t.i=d.i
                group by c.id,c.code order by 3,1""",[first,last+1]).fetchall()
            gaps=[dict(id=k,code=code,day=days[i],reason=classify(k,days[i],i in fills,events))
                  for k,code,i in missing]
            groups.append(dict(start=days[first],through=days[last],min_adv=p.get("min_adv"),
                               max_vol_pct=p.get("max_vol_pct"),
                               eligible=db.sql("select count(*) from candidates").fetchone()[0],
                               first_gap_per_listing=gaps))
            db.execute("drop table candidates")
    return groups


def review(package,history,out):
    verify_raw(history)
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_bytes())
    scope=meta["markets"]["US"]
    checked(package/"gold.parquet",meta["signals"])
    checked(package/"US.parquet",scope["sha256"])
    cash=package.parent/"cash-reconciliation/sensitivity.parquet"
    checked(cash,TAPE)
    def task(fn):
        with duckdb.connect(config={"threads":1}) as db:
            for name,path in (("signals",package/"gold.parquet"),("tape",package/"US.parquet"),
                              ("bars",history/"breadth-v14/bars-*.parquet"),
                              ("actions",history/"breadth-v14/actions.parquet"),("cash",cash)):
                db.read_parquet(str(path)).create_view(name)
            return fn.__name__,fn(db,scope["days"],history)
    with ThreadPoolExecutor(max_workers=3) as pool:
        report=dict(pool.map(task,[basis,dividends,exits]))
    report["opening_quarters"]=opening_quarters(package,scope,report)
    report.update(raw_digest=RAW,snapshot=PARENT,execution_authorized=False)
    out.mkdir(mode=0o700,exist_ok=True)
    payload=json.dumps(report,indent=2,allow_nan=False)
    with NamedTemporaryFile("w",dir=out,delete=False) as f:
        f.write(payload)
    Path(f.name).replace(out/"events.json")
    return report


if __name__=="__main__":
    review(*map(Path,sys.argv[1:]))
