"""Independent set comparison against the pre-existing path and review tables."""
import sys
from pathlib import Path

import duckdb

batch, archive, tape, output = map(Path, sys.argv[1:])
with duckdb.connect(config={"threads":2}) as db:
    for label, name in (("gaps","gaps"),("evidence","review"),("monthly","paths")):
        db.read_parquet(str(batch/f"*-{name}.parquet"),filename=True).create_view("source_rows",replace=True)
        db.execute(f"""create table {label} as select split_part(parse_filename(filename),'-',1) market,
                   * exclude(filename) from source_rows""")
    db.read_csv(str(batch/"cash.csv"),header=True,all_varchar=True).create_view("events")
    db.read_csv(str(output/"paths.csv"),header=True).create_view("reported")
    db.read_parquet(str(archive/"cash-*.parquet")).create_view("payments")
    db.read_parquet(str(archive/"receipts.parquet")).create_view("catalog")
    db.read_parquet(str(tape)).create_view("saved")
    db.execute("""create table expected as
        select g.market,g.id,m.fill,
         case when bool_and((c.kind='div' and c.market=e.market and c.code=e.code
              and p.denom=e.currency and abs(p.value_text::decimal(34,16)-e.amount::decimal(34,16))<=1e-12
              and e.route in ('matched','needs evidence') and s.id is not null
              and abs(s.amount-e.amount::double)<=1e-12
              and abs((1+s.ret)*s.prior_px-s.px-s.amount)<1e-8) is true)
         then if(bool_and(e.route='matched'),'issuer','archive') else 'blocked' end as level
        from gaps g join evidence v using(market,id,i)
        join monthly m using(market,id,k)
        left join events e on e.market=g.market and e.id::bigint=g.id
            and e.fill::date=m.fill and e.ex_date::date=v.day
        left join catalog c on c.receipt=e.receipt::bigint
        left join payments p on p.receipt=c.receipt and p.ex_date::date=v.day
        left join saved s on s.market=g.market and s.id=g.id and s.i=g.i and s.receipt=c.receipt
        group by g.market,g.id,m.fill
        having bool_and(g.role='holding' and v.cause='cash arithmetic matched')""")
    assert not db.sql("""(from expected except all from reported) union all
                        (from reported except all from expected) limit 1""").fetchone()
    print(db.sql("select level,count(*) from expected group by level").fetchall())
    print(db.sql("select count(*),countif(result='complete') from monthly").fetchone())
