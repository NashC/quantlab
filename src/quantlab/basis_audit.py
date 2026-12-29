"""Retrospective cross-checks. Ex-dates in planned holding intervals are review leads."""
from pathlib import Path
import sys

import duckdb
import pandas as pd

from quantlab.basis_replay import BASIS,CASH
from quantlab.canonical_backtest import INPUTS
from quantlab.qualified_replay import checked,json_bytes,publish,require,snap
from quantlab.rotation_dates import sessions
from quantlab.universe_returns import export

REPLAY="b71ded275f94c79a08209ecb8a04f462882b7f23e6f572b8e2725605bb6fd3ce"


def changed_portfolios(db):
    """Count additions, removals and weight changes in either direction."""
    return db.execute("""SELECT count(DISTINCT (scenario,signal))
        FROM orders o FULL JOIN excluded e USING(scenario,signal,code)
        WHERE o.code IS NULL OR e.code IS NULL OR abs(o.weight-e.weight)>1e-12""").fetchone()[0]


def audit(base,root):
    pins={"basis-replay-v1":REPLAY,"share-basis-v1":BASIS,"dividend-v1":CASH,"inputs-v4":INPUTS}
    for name,pin in pins.items():
        checked(base/name,pin)
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB"}) as db:
        for name,path in (("cash","dividend-v1/events"),("bars","share-basis-v1/bars"),
                          ("prices","inputs-v4/prices"),("orders","basis-replay-v1/liquidity"),
                          ("base_orders","basis-replay-v1/combined"),("excluded","basis-replay-v1/discount_hold")):
            db.read_parquet(str(base/(path+".parquet"))).create_view(name)
        days=sessions(dict(start_year=2011,end_year=2025))
        db.register("dates",pd.DataFrame(dict(day=pd.to_datetime(days),ix=range(len(days)))))
        require(not db.execute("""SELECT * FROM ((FROM orders EXCEPT ALL FROM base_orders) UNION ALL
           (FROM base_orders EXCEPT ALL FROM orders)) LIMIT 1""").fetchall(),"Liquidity target drift")
        db.execute("""CREATE TEMP TABLE windows AS
             WITH dates_by_signal AS (SELECT DISTINCT signal,planned FROM orders),
             bounds AS (SELECT signal,planned::DATE AS entry_day,lead(planned::DATE,1,DATE '2025-12-31')
                   OVER(ORDER BY signal) AS exit_day FROM dates_by_signal)
             SELECT b.*,ix FROM bounds b JOIN dates ON signal::DATE=day""")
        db.execute("""CREATE TEMP TABLE tvix AS
            WITH x AS (SELECT w.signal,w.entry_day,count(*) AS n,avg(p.volume*p.close_price) AS old_adv,
                  avg(b.dollar_volume) AS new_adv
              FROM windows w JOIN dates d ON d.ix BETWEEN w.ix-62 AND w.ix
              JOIN bars b ON b.session=d.day AND b.code='TVIX' AND b.valid
              JOIN prices p ON p.id=b.id AND p.session=b.session
              GROUP BY ALL HAVING count(*)=63)
            SELECT x.*,floor_usd FROM x CROSS JOIN (SELECT unnest([1000000,5000000,10000000,25000000]) floor_usd)
            WHERE old_adv<floor_usd AND new_adv>=floor_usd""")
        export(db,"SELECT * FROM tvix ORDER BY signal,floor_usd",root/"liquidity_crossings.csv")
        db.execute("""CREATE TEMP TABLE comparable AS
            SELECT code,ex_date,cash,alternate,observed-1 AS vendor_return,reinvested-1 AS economic_return,
                discounted-1 AS discount_return,finding FROM cash
            WHERE scope='traded' AND market='US' AND asset_class='ETF' AND currency='USD'""")
        db.execute("""CREATE TEMP TABLE exposure AS
           WITH held AS (SELECT o.code,w.entry_day,w.exit_day,w.ix,o.scenario FROM orders o JOIN windows w USING(signal)),
           counts AS (SELECT c.code,c.ex_date,countif(c.ex_date>h.entry_day AND c.ex_date<=h.exit_day) AS held_targets,
                  countif(d.ix BETWEEN h.ix-251 AND h.ix) AS ranking_targets
             FROM comparable c JOIN dates d ON c.ex_date=d.day JOIN held h ON c.code=h.code
             WHERE d.ix BETWEEN h.ix-251 AND h.ix OR (c.ex_date>h.entry_day AND c.ex_date<=h.exit_day)
             GROUP BY c.code,c.ex_date)
           SELECT c.*,coalesce(held_targets,0) AS held_targets,coalesce(ranking_targets,0) AS ranking_targets
           FROM comparable c LEFT JOIN counts USING(code,ex_date)""")
        require(db.execute("SELECT count(*)=190153 FROM exposure").fetchone()[0],"Lost cash events")
        export(db,"""SELECT * FROM exposure WHERE finding IN ('tracks_raw','alternate_amount_only','unexplained')
             ORDER BY held_targets DESC,ranking_targets DESC,code,ex_date""",root/"review.csv")
        stats=db.execute("""SELECT finding,count(*) AS dates,countif(held_targets>0) AS during_hold,
              countif(ranking_targets>0) AS during_rank,sum(held_targets) AS held_instances
              FROM exposure GROUP BY 1 ORDER BY 1""").fetchdf()
        changes=db.execute("""SELECT count(*),count(distinct signal) FROM tvix""").fetchone()
        targets=changed_portfolios(db)
        print(stats.to_string(index=False),changes,targets)
        report=dict(parents=pins,threshold_crossings=changes[0],signals=changes[1],
                    changed_portfolios=targets,stats=stats.to_dict("records"),certified=False,
                    files={p.name:snap.sha(p) for p in root.iterdir()})
        (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda root:audit(base,root))
