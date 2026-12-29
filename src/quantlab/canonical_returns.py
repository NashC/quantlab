"""Bounded EODHD return reconstruction. Values are descriptive, never trading authority."""
import ctypes
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

import duckdb
import exchange_calendars as xc
import numpy as np
import pandas as pd

from quantlab import canonical_math
from quantlab.action_triage import RECOVERY
from quantlab.archive_splits import blocks
from quantlab.normalization_review import CONFIG,PIN,dates,frozen,h,json_bytes,snap,publish,world
from quantlab.qualified_replay import checked
from quantlab.universe_returns import export

CAL={"US":"XNYS","TO":"XTSE","LSE":"XLON","XETRA":"XETR"}
STATUS=("start","invalid_bar","no_volume","gap","action_reject","action_conflict",
        "currency","invalid_terms","vendor_missing","match","cash_convention","rounding",
        "unexplained","extreme")
STRIDE=100000


def aggregate(db,source,target):
    db.execute(f"""CREATE TEMP TABLE {target} AS
        SELECT id,ex_date,count(*) AS events,min(kind) AS kind,
            CASE WHEN bool_and(amount IS NOT NULL AND amount>0 AND isfinite(amount))
                 THEN coalesce(sum(amount ORDER BY ordinal) FILTER(kind='cash'),max(amount)) END AS amount,
            coalesce(max(amount) FILTER(kind='split'),1) AS factor,
            countif(kind='split')<=1 AND count(*)=count(distinct (receipt,ordinal)) AS aggregated,
            bool_or(wrong_unit) AS wrong_unit,min(receipt) AS receipt,min(ordinal) AS ordinal
        FROM (
          SELECT h.id,d.ex_date,'cash' AS kind,d.original_amount::DOUBLE AS amount,
            d.currency IS DISTINCT FROM h.currency OR h.currency IS NULL AS wrong_unit,
            d.id AS receipt,d.ordinal FROM {source} h JOIN distributions d ON d.id=h.div_id
          UNION ALL
          SELECT id,ex_date,'split',CASE WHEN a>0 AND b>0 AND a<>b AND isfinite(a) AND isfinite(b)
              AND parts=2 THEN a/b END,false,receipt,ordinal FROM (
            SELECT h.id,s.ex_date,s.id AS receipt,s.ordinal,len(string_split(terms,'/')) AS parts,
            try_cast(split_part(terms,'/',1) AS DOUBLE) a,try_cast(split_part(terms,'/',2) AS DOUBLE) b
            FROM {source} h JOIN splits s ON h.split_id=s.id))
        GROUP BY id,ex_date ORDER BY id,ex_date""")


def dated_rejects(db,source,holds):
    """Recover reject dates only from the exact source receipt and ordinal."""
    from contextlib import closing
    from datetime import date
    rejected={}
    for endpoint in ("div","split"):
        rows=db.execute(f"""SELECT h.id,j.id,h.{endpoint}_hash,j.ordinal FROM {source} h
            JOIN rejects j ON j.id=h.{endpoint}_id ORDER BY j.id,j.ordinal""").fetchall()
        if not rows:
            continue
        with closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as raw:
            last=None
            for rid,receipt,digest,ordinal in rows:
                if last!=receipt:
                    blob,=raw.execute("SELECT original_zlib FROM responses WHERE rowid=?",[receipt]).fetchone()
                    original=h.original(blob,digest)
                    last=receipt
                try:
                    if ordinal < 0:
                        raise ValueError
                    value=original[ordinal]["date"]
                    day=date.fromisoformat(value)
                    if day.isoformat()!=value:
                        raise ValueError
                except (KeyError,TypeError,ValueError,IndexError):
                    rejected.setdefault(rid,[]).append(None)
                else:
                    rejected.setdefault(rid,[]).append((day-date(1970,1,1)).days)
    keys=[]
    for rid,count in db.execute(f"SELECT id,action_rejects FROM {source} WHERE action_rejects>0").fetchall():
        days=rejected.get(rid,[])
        if len(days)==count and all(d is not None and 0<=d+10000<STRIDE for d in days):
            holds[rid]=False
            keys.extend(rid*STRIDE+d+10000 for d in days)
    return np.asarray(keys,dtype=np.int64)


def prepare(db,n,base,root):
    checked(base/"recovery-v1",RECOVERY)
    db.execute("CREATE TEMP TABLE recovered AS SELECT * FROM read_parquet(?)",
               [str(base/"recovery-v1/prices.parquet")])
    db.execute("""CREATE TEMP TABLE history AS
        WITH rejected AS (SELECT id,count(*) AS lost FROM rejects WHERE id<=? GROUP BY id)
        SELECT p.id,p.market,p.code,l.currency,l.asset_class,p.source_rows,p.sha256 AS price_hash,
            d.id AS div_id,d.sha256 AS div_hash,d.source_rows AS dividends,
            s.id AS split_id,s.sha256 AS split_hash,s.source_rows AS splits,
            coalesce(rd.lost,0)+coalesce(rs.lost,0) AS action_rejects,coalesce(rp.lost,0) AS price_rejects
        FROM receipts p JOIN listings l USING(market,code)
        JOIN receipts d ON p.market=d.market AND p.code=d.code AND d.kind='div'
        JOIN receipts s ON p.market=s.market AND p.code=s.code AND s.kind='splits'
        LEFT JOIN rejected rd ON rd.id=d.id LEFT JOIN rejected rs ON rs.id=s.id
        LEFT JOIN rejected rp ON rp.id=p.id
        WHERE p.kind='eod' AND p.id<=? AND d.id<=? AND s.id<=? AND l.id<=?
        AND l.addressable ORDER BY p.id""",[n]*5)
    h.require(db.execute("SELECT count(*)=count(distinct id) AND count(*)=102699 FROM history").fetchone()[0],
              "Incomplete or duplicated feeds")
    export(db,"SELECT * FROM history ORDER BY id",root/"feeds.parquet")
    export(db,"""SELECT h.id AS eod_id,d.* FROM history h JOIN distributions d ON d.id=h.div_id
        ORDER BY h.id,d.ordinal""",root/"distributions.parquet")
    export(db,"""SELECT h.id AS eod_id,s.* FROM history h JOIN splits s ON s.id=h.split_id
        ORDER BY h.id,s.ordinal""",root/"splits.parquet")
    aggregate(db,"history","actions")
    export(db,"SELECT * FROM actions ORDER BY id,ex_date",root/"actions.parquet")
    calendars=np.full(n+1,-1,np.int8)
    holds=np.zeros(n+1,bool)
    sessions=np.full((len(CAL),STRIDE),-1,np.int32)
    for i,(m,venue) in enumerate(CAL.items()):
        days=xc.get_calendar(venue,start="1962-01-01",end="2026-12-31").sessions
        sessions[i,days.to_numpy().astype("datetime64[D]").astype(int)+10000]=np.arange(len(days))
        for rid,lost in db.execute("SELECT id,action_rejects FROM history WHERE market=?",[m]).fetchall():
            calendars[rid]=i
            holds[rid]=lost>0
    h.require(np.sum(calendars>=0)==102699,"Unknown market calendar")
    return calendars,holds,sessions,dated_rejects(db,"history",holds)


BARS="""
SELECT id::INT AS rid,ordinal::INT AS seq,(session-DATE '1970-01-01')::INT AS day,
       close_price::DOUBLE AS p,adjusted_close::DOUBLE AS adj,volume>0 AS traded,
       low>0 AND low<=least(open_price,close_price) AND high>=greatest(open_price,close_price)
       AND volume>=0 AS valid,false AS recovered
FROM prices WHERE id BETWEEN ? AND ?
UNION ALL SELECT id::INT,ordinal::INT,(session-DATE '1970-01-01')::INT,
       close_price::DOUBLE,adjusted_close::DOUBLE,true,true,true
FROM recovered WHERE id BETWEEN ? AND ? ORDER BY rid,seq
"""


def calculate(b,events,calendars,holds,sessions,rejected=()):
    ids,day,p,a=b["rid"],b["day"],b["p"],b["adj"]
    key=ids.astype(np.int64)*STRIDE+day+10000
    h.require(np.all(np.diff(key)>0) and np.all((day+10000>=0)&(day+10000<STRIDE)),"Bad session order")
    first=ids!=np.roll(ids,1)
    first[0]=True
    def pair(valid):
        return valid & np.roll(valid,1)
    valid=pair(b["valid"])
    traded=pair(b["traded"])
    cal=sessions[calendars[ids],day+10000]
    gap=(cal<=0)|(cal!=np.roll(cal,1)+1)|(b["seq"]!=np.roll(b["seq"],1)+1)
    reason=np.full(len(ids),9,np.uint8)
    with np.errstate(all="ignore"):
        prev=np.roll(p,1)
        raw=p/prev-1
        econ=raw.copy()
        pa=np.roll(a,1)
        vendor=a/pa-1
        vendor[first|~pair(a>0)]=np.nan
    action=np.zeros(len(ids),np.uint8)
    # Place each ex-date on its exact session. Block the next pair on an off-session action.
    k=events["rid"].astype(np.int64)*STRIDE+events["day"]+10000
    ix=np.searchsorted(key,k)
    present=ix<len(ids)
    present[present]=ids[ix[present]]==events["rid"][present]
    ix=ix[present]
    matched=key[ix]==k[present]
    amount=events["amount"][present]
    cash=events["cash"][present]
    bad=~np.isfinite(amount)|(amount<=0)
    factor=events.get("factor",np.ones(len(k)))[present]
    grouped=events.get("aggregated",events["events"]==1)[present]
    conflict=~matched|~grouped|(np.bincount(ix,minlength=len(ids))[ix]>1)
    action[ix]=np.where(cash,1,2)
    bad |= ~np.isfinite(factor)|(factor<=0)
    reason[ix[bad]]=7
    reason[ix[events["wrong_unit"][present]]]=6
    reason[ix[conflict]]=5
    action[ix[conflict]]=3
    with np.errstate(all="ignore"):
        econ[ix]=np.where(cash,canonical_math.gross(prev[ix],p[ix],amount,factor),canonical_math.gross(prev[ix],p[ix],split=amount))-1
        backward=np.where(cash & (prev[ix]/factor>amount),canonical_math.discounted(prev[ix]/factor,p[ix],amount)-1,np.nan)
        mismatch=np.abs(econ-vendor)>.0001
        on_grid=(np.round(a,4)==a)
        rounding=mismatch & (action==0) & pair(on_grid) & (np.abs(a-(1+econ)*pa)<=.00005*(2+econ))
        reason[(reason==9)&mismatch]=12
        reason[rounding]=11
        reason[ix[(reason[ix]==12)&(np.abs(vendor[ix]-backward)<=.0001)]]=10
    reason[(reason>=9)&~np.isfinite(vendor)]=8
    reason[np.isin(reason,[8,11,12])&((econ>=1)|(econ<=-.5))]=13
    # A reject on a non-session contaminates the interval crossing it.
    rejects=np.asarray(rejected,dtype=np.int64)
    pos=np.searchsorted(key,rejects)
    inside=(pos>0)&(pos<len(key))
    pos=pos[inside]
    reason[pos[(~first[pos])&(key[pos-1]<rejects[inside])]]=4
    reason[holds[ids]]=4
    reason[gap]=3
    # An observed fund value can support a valuation return without proving liquidity.
    indicative=np.where(~first & valid & ~traded & (reason>=8),econ,np.nan)
    # One untraded observation remains untradable. Book the cumulative
    # price move only on resumption, never across actions or missing sessions.
    safe=valid & ~gap & ~first & (action==0) & (reason>=8) & ~b["recovered"] & ~np.roll(b["recovered"],1)
    resume=(safe & np.roll(safe,1) & b["traded"] & ~np.roll(b["traded"],1)
            & np.roll(b["traded"],2) & (np.roll(a,2)>0) & (a>0))
    j=np.flatnonzero(resume)
    cumulative=p[j]/p[j-2]-1
    adjusted=a[j]/a[j-2]-1
    ok=np.isfinite(cumulative)&(cumulative>-1)&(np.abs(cumulative-adjusted)<=.0001)
    econ[j[ok]]=cumulative[ok]
    vendor[j[ok]]=adjusted[ok]
    reason[j[ok]]=9
    indicative[j[ok]]=np.nan
    traded[j[ok]]=True
    reason[~traded & (reason>=8)]=2
    reason[~valid]=1
    reason[first]=0
    econ[reason<8]=np.nan
    h.require(np.all(np.isfinite(econ[reason>=8]) & (econ[reason>=8]>-1)),"Invalid economic return")
    return pd.DataFrame(dict(id=ids,ordinal=b["seq"],session=day.astype("datetime64[D]"),
                             close_price=p,adjusted_close=a,recovered=b["recovered"],action=action,status=reason,
                             economic=econ,vendor=vendor,indicative=indicative))


def build(base,root):
    root=snap.destination(root)
    start=time.monotonic()
    with TemporaryDirectory() as tmp:
        dbpath=Path(tmp)/"snapshot.duckdb"
        src=dates.DEFAULT_DATABASE
        with duckdb.connect(str(src),read_only=True,config=CONFIG):
            h.require(not Path(str(src)+".wal").exists() and ctypes.CDLL(None).clonefile(
                os.fsencode(src),os.fsencode(dbpath),0)==0,"Need clean local clone")
        with duckdb.connect(str(dbpath),read_only=True,config=CONFIG) as db:
            n=frozen(db,base/"archive-splits-next")
            world.check_schema(db)
            h.require(world.table_checks(db)==db.execute("SELECT table_checks FROM checkpoint").fetchone()[0],
                      "Projection table mismatch")
            context=prepare(db,n,base,root)
            jobs=db.execute("SELECT id,source_rows FROM history ORDER BY id").fetchall()
            parts=list(blocks(jobs,1000000))
            rows=0
            code_counts=np.zeros(len(STATUS),np.int64)
            for i,(lo,hi) in enumerate(parts):
                path=root/f"daily-{i:03d}.parquet"
                b=db.execute(BARS,[lo,hi,lo,hi]).fetchnumpy()
                events=db.execute("""SELECT id::INT rid,(ex_date-DATE '1970-01-01')::INT AS day,
                    kind='cash' AS cash,events,factor,aggregated,coalesce(amount,'NaN'::DOUBLE) amount,wrong_unit
                    FROM actions WHERE id BETWEEN ? AND ?""",[lo,hi]).fetchnumpy()
                result=calculate(b,events,*context)
                rows+=len(result)
                code_counts+=np.bincount(result.status,minlength=len(STATUS))
                db.register("frame",result)
                export(db,"SELECT * REPLACE(session::DATE AS session) FROM frame",path)
                db.unregister("frame")
                if i%10==0:
                    print(i+1,len(parts),round(time.monotonic()-start,1),flush=True)
    h.require(rows==223391655+76488 and code_counts[0]==102580,"Unexpected coverage")
    files={p.name:snap.sha(p) for p in root.iterdir()}
    (root/"summary.json").write_bytes(json_bytes(dict(files=files,rows=rows,counts=dict(zip(STATUS,code_counts.tolist())),parent=PIN,recovery=RECOVERY,
             status=dict(enumerate(STATUS)),calendar=xc.__version__,venues=CAL,certified=False,
             schema=1,actions={0:"ordinary",1:"cash",2:"split",3:"conflict"})))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    h.require(not out.exists(),"Fresh destination required")
    publish(out,lambda stage:build(base,stage))
