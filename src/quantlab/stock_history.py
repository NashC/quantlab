"""US common-stock observations and trailing monthly membership proxies."""
from datetime import date
from pathlib import Path
import sys
import duckdb
import pandas as pd
import numpy as np
from quantlab.calendar import xnys
from quantlab.world_trade_dates import DEFAULT_DATABASE

FIRST,LAST=date(2009,12,1),date(2020,12,31)


def stage(base,out):
    out.mkdir(mode=0o700)
    with duckdb.connect(config={"threads":2,"memory_limit":"1800MB"}) as db:
        db.execute("set preserve_insertion_order=false")
        db.execute(f"ATTACH '{DEFAULT_DATABASE}' AS archive (READ_ONLY)")
        master=base/"master-v1/listings.parquet"
        src=base/"canonical-v3"
        db.read_parquet(str(master)).create_view("m")
        db.read_parquet(str(src/"feeds.parquet")).create_view("f")
        db.read_parquet(str(src/"daily-*.parquet")).create_view("d")
        days=xnys(FIRST,LAST).sessions_in_range(FIRST,LAST).tz_localize(None)
        db.register("cal",pd.DataFrame({"session":days,"i":np.arange(len(days),dtype="int32")}))
        db.execute("""create temp table directory as select m.code,m.name,m.venue,m.currency,m.population,
            m.identity_status,m.reason,m.listing_id,m.security_id,m.isin,f.id
            from m left join f on m.code=f.code and m.eod_id=f.id and f.market='US'
            where m.market='US' and m.asset_class='Common Stock'""")
        info=db.sql("from directory order by code").df()
        assert not info.id.dropna().duplicated().any()
        info.to_csv(out/"directory.csv",index=False)
        db.execute("""create temp table ids as select distinct d.id from directory d join archive.receipts r
              on d.id=r.id and d.code=r.code where r.kind='eod' and r.market='US'""")
        if db.sql("select count(*) from ids").fetchone()[0]!=info.id.notna().sum():
            raise ValueError("Mismatched archive ids")
        db.execute("""create temp table bars as select id,i,ordinal,close_price as px,
            case when status in (9,10,11) and not recovered and economic>-1 and isfinite(economic)
              then economic end as ret from d join cal using(session) join ids using(id)
              where session between ? and ?""",[FIRST,LAST])
        for low in range(int(info.id.min()),int(info.id.max())+1,4000):
            high=low+4000
            db.sql(f"""select b.id,b.i,b.px,b.ret,p.volume::double as volume
            from bars b left join (select p.id,p.ordinal,c.i,p.volume,p.close_price
            from archive.prices p join ids using(id) join cal c using(session)
            where p.id >= {low} and p.id < {high} and p.session between date '2009-12-01' and date '2020-12-31') p
            on b.id=p.id and b.ordinal=p.ordinal and b.i=p.i and b.px=p.close_price::double
            where b.id >= {low} and b.id < {high} order by b.id,b.i""").write_parquet(str(out/f"bars-{low}.parquet"))
        print(db.read_parquet(str(out/"bars-*.parquet")).aggregate("count(*),count(volume),count(distinct id)").fetchall())


if __name__=="__main__":
    stage(*map(Path,sys.argv[1:]))
