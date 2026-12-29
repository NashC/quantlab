"""Join checked price partitions to a directory master. Never splice or authorize holdings."""
import json
from pathlib import Path
import sys

import duckdb

from quantlab.canonical_returns import STATUS
from quantlab import rotation_dates
from quantlab.history_grades import ECONOMIC
from quantlab.normalization_review import PIN,h,json_bytes,publish,snap
from quantlab.qualified_replay import checked
from quantlab.recovery_qualification import GRADES
from quantlab.universe_returns import export

MASTER="22da59b51fc827d1fbe2fc26209e2c6a635f6d52c54a8bbaee60953e28b857c8"


def attach(db,base,pin):
    master=base/"master-v1"
    daily=base/"canonical-v3"
    directory=checked(master,MASTER)
    doc=checked(daily,pin)
    h.require(directory["checkpoint"]==doc["parent"]==PIN and doc["schema"]==1 and
              doc["status"]=={str(i):s for i,s in enumerate(STATUS)},"Different archive or schema")
    for name,folder in (("listings",master),("mappings",master),("feeds",daily),("actions",daily),
                        ("distributions",daily),("splits",daily)):
        db.read_parquet(str(folder/(name+".parquet"))).create_view(name)
    db.read_parquet([str(daily/k) for k in sorted(doc["files"]) if k.startswith("daily-")]).create_view("daily")
    db.execute("CREATE TEMP TABLE reasons AS SELECT unnest(?) AS reason,generate_subscripts(?,1)-1 AS status",
               [list(STATUS)]*2)
    db.execute("""CREATE TEMP TABLE instruments AS SELECT f.*,l.listing_id,l.security_id,l.isin,
        l.identity_status,l.reason AS identity_reason,l.observed_at,l.venue FROM feeds f
        JOIN listings l ON l.eod_id=f.id AND l.market=f.market AND l.code=f.code
        AND l.currency IS NOT DISTINCT FROM f.currency AND l.asset_class IS NOT DISTINCT FROM f.asset_class""")
    h.require(db.execute("SELECT count(*)=102699 AND count(DISTINCT id)=102699 FROM instruments").fetchone()[0],
              "Unbound instruments")
    return doc


def audit(base,pin,root):
    with duckdb.connect(config={"threads":3,"memory_limit":"2GB","temp_directory":str(root.parent/"spill")}) as db:
        doc=attach(db,base,pin)
        db.execute("""CREATE TEMP TABLE coverage AS SELECT id,count(*) AS bars,countif(recovered) AS restored,
            min(session) AS first_session,max(session) AS last_session,count(economic) AS built,
            count(indicative) AS indicative_only,countif(status=9) AS matches,countif(status=10) AS cash_method,
            countif(status=11) AS rounding,countif(status=12) AS unexplained,countif(status=13) AS extreme,
            countif((status>=8)<>(economic IS NOT NULL) OR (status=2)<>(indicative IS NOT NULL)
                OR (economic IS NOT NULL AND (NOT isfinite(economic) OR economic<=-1))
                OR (indicative IS NOT NULL AND (NOT isfinite(indicative) OR indicative<=-1))) AS errors
            FROM daily GROUP BY id""")
        n,rebuilt,restored,errors=db.execute("""SELECT sum(bars),sum(built),sum(restored),sum(errors)
            FROM coverage""").fetchone()
        h.require((n,restored,errors)==(doc["rows"],76488,0) and db.execute("""SELECT count(*)=0
            FROM instruments LEFT JOIN coverage USING(id) WHERE source_rows-price_rejects<>
            coalesce(bars-restored,0)""").fetchone()[0],"Missing rows or invalid returns")
        export(db,"""SELECT * FROM instruments LEFT JOIN coverage USING(id) ORDER BY id""",root/"index.parquet")
        export(db,"""SELECT market,asset_class,identity_status,count(*) AS histories,sum(bars) AS bars,
            sum(built) AS built,sum(indicative_only) AS indicative_only,sum(cash_method) AS cash_method,
            sum(unexplained) AS unexplained,sum(extreme) AS extreme FROM instruments
            LEFT JOIN coverage USING(id) GROUP BY ALL ORDER BY 1,2,3""",root/"coverage.csv")
        print("Validated coverage",n,rebuilt,flush=True)
        actions=db.execute("""SELECT sum(events),count(*),countif(events>1) FROM actions""").fetchone()
        h.require(db.execute("""SELECT (SELECT count(*) FROM distributions)+(SELECT count(*) FROM splits)""")
                  .fetchone()[0]==actions[0],"Event accounting mismatch")
        checked(base/"economic-series",ECONOMIC)
        checked(base/"history-grades-v2",GRADES)
        db.read_csv(str(base/"history-grades-v2/grades.csv"),all_varchar=True).create_view("grades")
        db.read_parquet(str(base/"economic-series/series.parquet")).create_view("prior_series")
        db.read_parquet(str(base/"history-grades-v2/windows.parquet")).create_view("prior_windows")
        db.execute("""CREATE TEMP TABLE etf AS SELECT code,session,economic,status FROM daily
            JOIN instruments USING(id) WHERE market='US' AND currency='USD' AND asset_class='ETF'
            AND session BETWEEN '2009-12-31' AND '2025-12-31'""")
        matched=db.execute("""SELECT count(*),count(economic),countif(abs(economic-reconstructed)>1e-12),
            countif(economic IS NULL),max(abs(economic-reconstructed))
            FROM prior_series LEFT JOIN etf USING(code,session) WHERE reconstructed IS NOT NULL""").fetchone()
        h.require(matched[0]==8626974 and matched[2]==0,"Prior economic return mismatch")
        export(db,"""SELECT code,session,reconstructed,status FROM prior_series LEFT JOIN etf USING(code,session)
            WHERE reconstructed IS NOT NULL AND economic IS NULL ORDER BY code,session""",root/"held.csv")
        dates=rotation_dates.sessions(dict(start_year=2011,end_year=2025))
        db.execute("""CREATE TEMP TABLE signals AS SELECT unnest(?::DATE[]) AS session,
                       generate_subscripts(?,1) AS i""",[dates,dates])
        export(db,"""WITH conventions AS (
            SELECT e.code,e.session,i FROM etf e JOIN signals USING(session) WHERE status=10)
            SELECT w.code,w.signal,w.target_count,w.difference_bp,w.cash_method,
              count(c.i) AS matched_events FROM prior_windows w JOIN signals s ON w.signal=s.session
            JOIN listings l ON l.market='US' AND w.code=l.code
            LEFT JOIN conventions c ON c.code=w.code AND c.i BETWEEN s.i-251 AND s.i
            WHERE w.status='cash_method' AND w.window_grade='sensitive' AND w.code IN
            (SELECT code FROM grades WHERE identity_screen='no_flag')
            GROUP BY ALL ORDER BY w.code,w.signal""",root/"cash-windows.parquet")
        cash=db.execute("""SELECT count(*),countif(cash_method=matched_events),sum(target_count),
            countif(matched_events>0) FROM read_parquet(?)""",[str(root/"cash-windows.parquet")]).fetchone()
        h.require(cash[0]==64734 and cash[2]==27174,"Historical window mismatch")
        counts=db.execute("""SELECT countif(identity_status='quarantine'),sum(built)
            FILTER(WHERE identity_status<>'quarantine') FROM instruments LEFT JOIN coverage USING(id)""").fetchone()
    summary=dict(returns=pin,master=MASTER,checkpoint=PIN,certified=False,bars=n,built=rebuilt,
                 action_rows=actions[0],action_dates=actions[1],multiple=actions[2],
                 prior=dict(zip(("built","matched","different","held","max_error"),matched)),
                 cash=dict(zip(("windows","same_count","target_uses","supported"),cash)),
                 quarantined_feeds=counts[0],built_without_identity_holds=counts[1],
                 files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(summary))
    print(summary)


if __name__=="__main__":
    base,pin,out=sys.argv[1:]
    publish(Path(out),lambda stage:audit(Path(base),pin,stage))
