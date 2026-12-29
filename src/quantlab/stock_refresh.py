"""Extend local discovery windows from complete EODHD receipts without locking the collector."""
from collections import defaultdict
from contextlib import closing
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from quantlab import stock_gold
from quantlab.canonical_increment import actions, cr, dates, h, world
from quantlab.gold_universe import CAL, xc


def venue_days(market):
    return xc.get_calendar(CAL[market],start="2009-12-01",end="2020-12-31").sessions.tz_localize(None)


def intake(root, market, out, days, *, previous=None, through=None, fresh=False, closed_dates=()):
    base=root/"breadth-v15"/market if previous is None else previous
    if fresh:
        prior=pd.DataFrame(columns="id code asset_class population identity_status reason venue currency isin".split())
    else:
        prior=pd.read_csv(base/"directory.csv",keep_default_na=False)
    with closing(h.connection(h.ROOT/(dates.VINTAGE+".sqlite"))) as src:
        raw=pd.DataFrame(src.execute("select rowid,job from responses where job glob ? and rowid<=?",(f"* {market} *", through or 2**63-1)),
                         columns=["receipt","job"])
        raw[["kind","market","code"]]=raw.job.str.split(" ",n=2,expand=True)
        feed=raw.pivot(index="code",columns="kind",values="receipt")[["eod","div","splits"]].dropna().astype(int)
        directory=duckdb.read_parquet(str(root/"master-v1/listings.parquet")).filter(
            f"market='{market}' and asset_class in ('Common Stock','ETF')").df()
        new=directory.merge(feed,on="code",validate="one_to_one").rename(columns={"eod":"id","div":"div_id","splits":"split_id"})
        if not set(zip(prior.code,prior.id))<=set(zip(new.code,new.id)):
            raise ValueError("Regional receipts changed")
        new=new[~new.id.isin(prior.id)].sort_values("id")
        pd.concat([prior,new[prior.columns]]).to_csv(out/"directory.csv",index=False)
        events=[]
        for start in range(0,len(new),120):
            chunk=new.iloc[start:start+120].copy()
            batch=defaultdict(list)
            for rid in chunk[["id","div_id","split_id"]].to_numpy().ravel():
                item=src.execute(f"select {world.COLUMNS} from responses where rowid=?",(int(rid),)).fetchone()
                receipt,rows=world.checked(item,{})
                world.stage(batch,receipt,[r for r in rows if "2009-12-01"<=r["date"]<="2020-12-31"])
            with duckdb.connect(config={"threads":2}) as db:
                db.execute(world.DDL)
                for table,rows in batch.items():
                    world.append(db,table,rows)
                db.execute("""create temp table additions as select *,
                    (select count(*) from distributions where id=c.div_id)+(select count(*) from rejects where id=c.div_id) dividends,
                    (select count(*) from splits where id=c.split_id)+(select count(*) from rejects where id=c.split_id) splits,
                    (select count(*) from rejects where id in (c.div_id,c.split_id)) action_rejects
                    from chunk c""")
                actions(db)
                events.append(db.sql("from events").df())
                bars(db,days,out/f"bars-new-{start}.parquet",closed_dates=closed_dates)
            print(market,start,len(new),flush=True)
    for path in (() if fresh else base.glob("bars-*.parquet")):
        target=out/path.name if previous is None else out/("bars-prior-"+path.name)
        if not target.exists():
            target.symlink_to(path)
    old=duckdb.read_parquet(str(root/"canonical-v3/actions.parquet" if previous is None else base/"all_actions.parquet")).filter(
        "ex_date between '2009-12-01' and '2020-12-31'").df()
    a=pd.concat([old[old.id.isin(prior.id)],*events],ignore_index=True)
    duckdb.from_df(a).write_parquet(str(out/"all_actions.parquet"))
    a["i"]=days.get_indexer(a.ex_date)
    duckdb.from_df(a[a.i>=0]).write_parquet(str(out/"actions.parquet"))


def remove_placeholders(b,days,closed_dates):
    """Skip flat zero-volume records on confirmed non-sessions before computing lags."""
    closed=pd.DatetimeIndex(closed_dates)
    if len(closed.intersection(days)):
        raise ValueError("Attempt to drop a live session")
    holiday=np.isin(b["day"],closed.to_numpy().astype("datetime64[D]").astype(int))
    mask=holiday & (b["volume"]==0) & (b["rid"]==np.roll(b["rid"],1))
    mask &= (b["seq"]==np.roll(b["seq"],1)+1) & (b["p"]>0) & (b["adj"]>0)
    for key in ("p","adj"):
        mask &= b[key]==np.roll(b[key],1)
    mask[0]=False
    kept={k:v[~mask] for k,v in b.items()}
    kept["seq"]=kept["seq"]-np.cumsum(mask,dtype=np.int32)[~mask]
    return kept


def bars(db,days,path,*,closed_dates=()):
    sql=cr.BARS.split("UNION ALL")[0].replace("false AS recovered","false AS recovered,volume::double as volume")
    b=db.execute(sql+" order by rid,seq",[0,2**31-1]).fetchnumpy()
    if not len(b["rid"]):
        return
    if closed_dates:
        n=len(b["rid"])
        b=remove_placeholders(b,days,closed_dates)
        print("holiday placeholders",n-len(b["rid"]),flush=True)
    cal=np.zeros(int(b["rid"].max())+1,np.int8)
    holds=np.zeros_like(cal,bool)
    for rid, in db.sql("select id from additions where action_rejects>0").fetchall():
        if rid<len(holds):
            holds[rid]=True
    sessions=np.full((1,cr.STRIDE),-1,np.int32)
    sessions[0,days.to_numpy().astype("datetime64[D]").astype(int)+10000]=np.arange(len(days))
    e=db.sql("""select id::int rid,(ex_date-date '1970-01-01')::int as day,kind='cash' as cash,
        events,factor,aggregated,coalesce(amount,'NaN'::double) amount,wrong_unit from events""").fetchnumpy()
    r=cr.calculate(b,e,cal,holds,sessions)
    r["volume"]=b["volume"]
    r["i"]=days.get_indexer(r.session)
    duckdb.sql("""select id,i,close_price px,adjusted_close adj,status,recovered,economic ret,
        volume,false unmatched,vendor from r where i>=0 order by id,i""").write_parquet(str(path))


def signals(root,market,folder=None):
    folder=folder or root/"breadth-v18"/market
    days=venue_days(market)
    directory=pd.read_csv(folder/"directory.csv",keep_default_na=False)
    with duckdb.connect(config={"threads":2}) as db:
        db.register("cal",pd.DataFrame(dict(session=days,i=range(len(days)))))
        db.read_parquet(str(folder/"window-*.parquet")).create_view("w")
        db.read_parquet(str(folder/"pairs.parquet")).create_view("pairs")
        db.read_parquet(str(folder/"bars-*new-*.parquet")).create_view("extra")
        db.read_parquet(str(root/"canonical-v3/daily-*.parquet")).create_view("d")
        db.execute("""create temp table alt as select id,i,abs(vendor-economic)*10000 gap
            from d join cal using(session) join directory using(id) where status=10
            union all select id,i,abs(vendor-ret)*10000 from extra where status=10""")
        result=db.sql("""with hits as (select left_id id,k from pairs union select right_id,k from pairs),
        hist as (select w.*,max(h.k) over(partition by w.id order by w.k) as seen
                 from w left join hits h using(id,k)),
        sums as (select w.id,w.k,sum(gap) as gap_bp from w join alt on w.id=alt.id
                 and alt.i between w.k-252 and w.k-1 group by all having count(*)=count(gap))
        select h.id,d.code,d.asset_class,d.currency,c.session as fill,h.px,h.adv,s.gap_bp,
            'as-traded-v1' basis_version,
            case when h.exact and h.liquid then 'Gold'
                 when h.liquid and s.gap_bp<=5 then 'Cash5' else 'Silver' end as tier
            from hist h join directory d using(id) join cal c on c.i=h.k
            left join sums s on h.id=s.id and h.k=s.k
            where h.clean and h.traded and d.identity_status='directory_only'
                and (h.seen is null or h.k-h.seen>=252) order by fill,h.id""").df()
        db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("bars")
        db.sql("""with obs as (select id,count(*) n from bars group by id)
            select d.asset_class,d.population,count(distinct d.id) feeds,
            count(distinct d.id) filter(n>0) observed,sum(coalesce(n,0)) observations
            from directory d left join obs using(id) group by all""").df().to_csv(folder/"feeds.csv",index=False)
    duckdb.from_df(result).write_parquet(str(folder/"signals.parquet"))
    if market=="TO":
        duckdb.from_df(result[result.currency.eq("CAD")]).write_parquet(str(folder.parent/"toronto_signals.parquet"))
    totals=result.merge(directory[["id","population"]],on="id").groupby(["asset_class","population","tier"]).agg(
        listings=("id","nunique"),months=("id","size")).reset_index()
    totals.to_csv(folder/"tiers.csv",index=False)
    print(market,totals[totals.tier=="Gold"])


if __name__=="__main__":
    root=Path(sys.argv[1])
    market=sys.argv[2]
    days=venue_days(market)
    folder=root/"breadth-v18"/market
    folder.mkdir(parents=True,exist_ok=True)
    intake(root,market,folder,days)
    fills=np.flatnonzero((days.year>=2011)&(days.month!=np.roll(days.month,1)))
    stock_gold.windows(root,folder,(days,fills))
    stock_gold.peers(folder)
    signals(root,market)
