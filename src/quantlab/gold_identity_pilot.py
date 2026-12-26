"""Compare a one-month lagged identity rule with the global same-month screen."""
from pathlib import Path
import json

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require


def measure(db):
    # At the previous month-end, retain one listing per ISIN in deterministic
    # market and ID order. No current-month peers, liquidity, returns or fill status.
    require(db.sql("""select count(*)=count(distinct (market,id,date_trunc('month',fill)))
                   and bool_and(signal<fill and fill<='2020-12-31') from gold""").fetchone()[0],
            "Duplicate or invalid listing dates")
    db.execute("""create or replace temp table decisions as
      with base as (select market,id,isin,asset_class,currency,signal,fill,isin_lines,
                         date_trunc('month',fill) as m
                   from gold where length(isin)=12 and cash_flag=''),
      prior as (select * from base
                qualify row_number() over(partition by m,isin order by market,id)=1)
      select b.*,b.isin_lines=1 as baseline,p.id is not null as lagged
      from base b left join prior p on b.isin=p.isin and b.id=p.id and b.market=p.market
        and b.asset_class=p.asset_class and b.currency=p.currency
        and p.m+interval '1 month'=b.m and p.fill<=b.signal""")
    require(not db.sql("""select count(*) from (select isin,m from decisions where lagged
                    group by all having count(*)>1)""").fetchone()[0],"Nonunique lagged line")
    names=["baseline","lagged","gained","lost"]
    values=db.sql("""select countif(baseline),countif(lagged),countif(lagged and not baseline),
                         countif(baseline and not lagged) from decisions""").fetchone()
    require(values[0]+values[2]-values[3]==values[1],"Identity count mismatch")
    return dict(zip(names,values))


def audit(root):
    checked(root/"execution.json",PARENT)
    checked(root/"gold.parquet",json.loads((root/"execution.json").read_bytes())["signals"])
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        return dict(release=PARENT,automatic_promotion=False,**measure(db))


if __name__=="__main__":
    import sys
    print(json.dumps(audit(Path(sys.argv[1]))))
