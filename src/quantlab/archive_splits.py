"""Screen all normalized EODHD histories for unrecorded changes of share basis."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import duckdb

from quantlab import archive_catalog, quality_snapshot as snap, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.universe_returns import export


# Only a coarse prefilter. Include 5:4 and larger price scales in either direction.
# A window never crosses receipt boundaries, even for the same ticker.
MOVES = """
WITH raw AS (
 SELECT id,session,ordinal,open_price::DOUBLE AS opening,close_price::DOUBLE AS cl,
        adjusted_close::DOUBLE AS adj, volume>0 AS traded,
        coalesce(low>0 AND low<=open_price AND low<=close_price
                 AND high>=open_price AND high>=close_price,false) AS valid
 FROM prices WHERE id BETWEEN ? AND ?
), windowed AS (
 SELECT *,lag(cl) OVER w AS prior_close, lag(adj) OVER w AS prior_adj,
        lag(traded) OVER w AS prior_traded,lag(valid) OVER w AS prior_valid,
        lag(session) OVER w AS prior_session,lag(session,2) OVER w AS earlier,
        lead(session) OVER w AS later,lead(CASE WHEN valid AND traded THEN cl END) OVER w AS following
 FROM raw WINDOW w AS (PARTITION BY id ORDER BY session,ordinal)
)
SELECT * FROM windowed
WHERE opening>0 AND prior_close>0 AND (opening>=1.15*prior_close OR opening<=.87*prior_close)
"""


def blocks(receipts, limit=650000):
    start = last = None
    n = 0
    for row_id,rows in receipts:
        if start is not None and n+rows>limit:
            yield start,last
            start,n = None,0
        if start is None:
            start = row_id
        last = row_id
        n+=rows
    if start is not None:
        yield start,last


def extract(db,root):
    # Keep intermediate results on disk, outside the in-memory read-only projection.
    export(db,"""SELECT r.market,r.code,r.id,r.source_rows,r.sha256 AS eod_sha256,
            s.sha256 AS split_sha256,d.sha256 AS div_sha256,l.asset_class,l.currency,l.population,
            coalesce(r.market='US' AND l.asset_class='ETF' AND l.currency='USD',false) AS focus
        FROM receipts r LEFT JOIN listings l ON l.market=r.market AND l.code=r.code AND l.addressable
        LEFT JOIN receipts s ON r.market=s.market AND s.code=r.code AND s.kind='splits'
        LEFT JOIN receipts d ON r.market=d.market AND d.code=r.code AND d.kind='div'
        WHERE r.kind='eod' ORDER BY r.id""",root/"receipts.parquet")
    export(db,"""SELECT market,code,kind,ex_date FROM receipts JOIN splits USING(id)
         UNION ALL SELECT market,code,kind,ex_date FROM receipts JOIN distributions USING(id)""",
         root/"events.parquet")
    export(db,"""SELECT market,code,kind,count(*) AS rejected FROM receipts JOIN rejects USING(id)
         WHERE kind IN ('div','splits','eod') GROUP BY ALL""",root/"rejects.parquet")
    export(db,"""SELECT id,min(session) AS first_session,max(session) AS last_session,
        count(*) AS normalized FROM prices GROUP BY id""",root/"counts.parquet")
    receipts = db.execute("SELECT id,source_rows FROM receipts WHERE kind='eod' ORDER BY id").fetchall()
    parts=list(blocks(receipts))
    for i,bounds in enumerate(parts):
        export(db,MOVES,root/f"moves-{i:05d}.parquet",list(bounds))
        if i%50==0:
            print(f"Scanned {i+1}/{len(parts)} batches",flush=True)


def capture(stage):
    with archive_catalog.verified_snapshot(world_trade_dates.DEFAULT_DATABASE,
            world_trade_dates.DEFAULT_QUALITY) as (db,(cp,_)):
        print("Verified",cp,flush=True)
        extract(db,stage)
    report=dict(checkpoint=cp,files={p.name:snap.sha(p) for p in stage.iterdir()})
    (stage/"manifest.json").write_bytes(json_bytes(report))
    print("Captured",snap.sha(stage/"manifest.json"),flush=True)


MULTIPLES = (1.25,1.5,2,3,4,5,6,7,8,10,12,15,20,25,30,40,50,75,100,150,200,250,500,1000)
SHAPES = """
WITH pre AS (
  SELECT *,opening/prior_close AS price_multiple FROM moves
  WHERE prior_valid AND valid AND abs(cl/opening-1)<=.10
   AND session>prior_session AND prior_session IS DISTINCT FROM earlier
   AND session IS DISTINCT FROM later
)
SELECT p.*,1/s.scale AS share_factor,cl/prior_close/s.scale-1 AS hypothetical_return
FROM pre p JOIN scales s ON price_multiple BETWEEN .925*s.scale AND 1.075*s.scale
QUALIFY row_number() OVER (PARTITION BY id,session
                           ORDER BY abs(price_multiple/s.scale-1),scale)=1
"""

STATUS = """
CASE WHEN split_count>0 THEN 'recorded_split'
     WHEN cash_count>0 THEN 'cash_overlap'
     WHEN NOT action_ok THEN 'incomplete_actions'
     WHEN NOT coalesce(traded AND prior_traded,false) THEN 'volume_review'
     WHEN session-prior_session>7 THEN 'long_gap'
     WHEN following IS NULL OR later-session>7 OR later<=session THEN 'no_confirmation'
     WHEN abs(following/prior_close-1)<=.10 THEN 'reversal'
     WHEN coalesce(prior_adj,0)<=0 OR coalesce(adj,0)<=0 THEN 'missing_adjusted'
     WHEN abs(adj/prior_adj-cl/prior_close*share_factor)<=.0001 THEN 'adjusted_supports_factor'
     WHEN abs(adj/prior_adj-cl/prior_close)>.0001 THEN 'adjusted_conflict'
     WHEN least(prior_close,opening,cl)<1 THEN 'low_nominal_price'
     ELSE 'scale_review' END
"""


def classify(db):
    db.execute("""CREATE TABLE scales AS SELECT unnest(?::DOUBLE[]) AS scale""",
               [list(MULTIPLES)+[1/x for x in MULTIPLES]])
    db.execute("CREATE TABLE shapes AS "+SHAPES)
    db.execute("""CREATE TABLE event_counts AS
        SELECT s.id,s.session,countif(e.kind='splits') AS split_count,
               countif(e.kind='div') AS cash_count
        FROM shapes s JOIN receipts r USING(id) JOIN events e
          ON e.market=r.market AND e.code=r.code
          AND e.ex_date>s.prior_session AND e.ex_date<=s.session
        GROUP BY s.id,s.session""")
    db.execute("""CREATE TABLE reviewed AS
       WITH cases AS (
        SELECT s.*,coalesce(c.split_count,0) AS split_count,coalesce(c.cash_count,0) AS cash_count,
               r.action_ok FROM shapes s JOIN inventory r USING(id)
               LEFT JOIN event_counts c USING(id,session))
       SELECT id,session,prior_session,prior_close,opening,cl AS close,following,later AS following_date,
              share_factor,hypothetical_return,cl/prior_close-1 AS observed_return,
              CASE WHEN prior_adj>0 AND adj>0 THEN adj/prior_adj-1 END AS adjusted_return,
              split_count,cash_count,"""+STATUS+" AS status FROM cases")


def summarize(db,focus):
    filt = " WHERE focus" if focus else ""
    info = db.execute("""SELECT count(*),countif(normalized>0),sum(source_rows),sum(normalized),
           sum(eod_rejects),min(first_session)::VARCHAR,max(last_session)::VARCHAR
           FROM inventory"""+filt).fetchone()
    groups = db.execute("""SELECT status,count(*),count(DISTINCT id)
          FROM reviewed JOIN inventory USING(id)"""+filt+" GROUP BY status").fetchall()
    candidates=db.execute("""SELECT count(*),count(DISTINCT id) FROM reviewed JOIN inventory USING(id)
                WHERE status IN ('scale_review','adjusted_supports_factor')""" +
                (" AND focus" if focus else "")).fetchone()
    return dict(zip(("receipts","nonempty","source_rows","normalized","rejected","first","last"),info),
                shapes=sum(n for _,n,_ in groups),statuses={s:dict(events=n,series=c) for s,n,c in groups},
                review_events=candidates[0],review_series=candidates[1])


PRIORITY = """
WITH review AS (
  SELECT * FROM results WHERE status IN ('scale_review','adjusted_supports_factor')
    AND (share_factor>=2 OR share_factor<=0.5) AND least(prior_close,opening,close)>=1
    AND abs(following*share_factor/prior_close-1)<=.15
    AND abs(opening*share_factor/prior_close-1)<=.03
), nearby AS (
  SELECT id,session,min(abs(ex_date-session)) AS split_days_away FROM review
  JOIN events USING(market,code)
  WHERE kind='splits' AND abs(ex_date-session)<=7 GROUP BY id,session)
SELECT *, CASE WHEN split_days_away IS NOT NULL THEN 'nearby_split'
             WHEN status='adjusted_supports_factor' THEN 'adjusted_evidence'
             ELSE 'scale_only' END AS basis
FROM review LEFT JOIN nearby USING(id,session)
"""


def report(stage,key,root):
    require(snap.sha(stage/"manifest.json")==key,"Different capture")
    manifest=json.loads((stage/"manifest.json").read_bytes())
    parts=manifest["files"]
    require(parts and all(Path(name).name==name and snap.sha(stage/name)==h for name,h in parts.items()),
            "Different evidence")
    with duckdb.connect(":memory:",config={"threads":2,"memory_limit":"2GB",
                                "temp_directory":str(root/"spill")}) as db:
        for name in ("counts","receipts","events","rejects"):
            db.read_parquet(str(stage/(name+".parquet"))).create_view(name)
        db.read_parquet([str(stage/name) for name in parts if name.startswith("moves-")]).create_view("moves")
        db.execute("""CREATE TABLE inventory AS
            WITH rejected AS (
               SELECT market,code,sum(CASE WHEN kind='eod' THEN rejected ELSE 0 END) AS eod_rejects,
                     sum(CASE WHEN kind<>'eod' THEN rejected ELSE 0 END) AS other_rejects
               FROM rejects GROUP BY market,code)
            SELECT r.*,first_session,last_session,coalesce(normalized,0) AS normalized,
                   coalesce(eod_rejects,0) AS eod_rejects,
                   split_sha256 IS NOT NULL AND div_sha256 IS NOT NULL AND
                     coalesce(other_rejects,0)=0 AS action_ok
            FROM receipts r LEFT JOIN counts USING(id) LEFT JOIN rejected USING(market,code)""")
        require(db.execute("""SELECT count(*)=count(distinct id)
                     AND bool_and(normalized+eod_rejects=source_rows)
                     AND sum(normalized)=(SELECT sum(normalized) FROM counts)
                     FROM inventory""").fetchone()[0],"Incomplete coverage")
        classify(db)
        db.execute("""CREATE VIEW results AS SELECT market,code,asset_class,currency,focus,
             s.*,eod_sha256,split_sha256,div_sha256 FROM reviewed s JOIN inventory USING(id)""")
        export(db,"""SELECT * FROM results WHERE status IN ('scale_review','adjusted_supports_factor')
            ORDER BY market,code,session""",root/"candidates.csv")
        db.execute("CREATE TABLE priority AS "+PRIORITY)
        export(db,"SELECT * FROM priority ORDER BY market,code,session",root/"priority.csv")
        export(db,"SELECT * FROM reviewed ORDER BY id,session",root/"shapes.parquet")
        export(db,"SELECT * FROM inventory ORDER BY id",root/"inventory.parquet")
        export(db,"""SELECT market,asset_class,count(*) AS series,sum(normalized) AS bars,
                 sum(eod_rejects) AS rejects, sum(coalesce(hits,0)) AS candidates
               FROM inventory LEFT JOIN (SELECT id,count(*) AS hits FROM reviewed
                  WHERE status IN ('scale_review','adjusted_supports_factor') GROUP BY id) USING(id)
               GROUP BY market,asset_class ORDER BY market,asset_class""",root/"coverage.csv")
        result=dict(checkpoint=manifest["checkpoint"],capture=key,all=summarize(db,False),
                    usd_us_etf=summarize(db,True),certified=False,applied=0)
        result["priority"]={k:dict(events=n,series=c,focus_events=f,focus_series=t)
            for k,n,c,f,t in db.execute("""SELECT basis,count(*),count(distinct id),
            countif(focus),count(distinct id) FILTER (WHERE focus)
            FROM priority GROUP BY basis""").fetchall()}
    result["files"]={p.name:snap.sha(p) for p in root.iterdir() if p.is_file()}
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result)


if __name__=="__main__":
    os.umask(0o077)
    mode,dest,*args=sys.argv[1:]
    out=Path(dest)
    parent=snap.destination(out.parent)
    target=parent/out.name
    require(not target.exists() and not target.is_symlink(),"Choose a fresh destination")
    with TemporaryDirectory(dir=parent) as tmp:
        stage=Path(tmp)/"data"
        stage.mkdir()
        if mode=="capture" and not args:
            capture(stage)
        else:
            require(mode=="report" and len(args)==2,"Use capture OUT or report OUT CAPTURE KEY")
            report(Path(args[0]),args[1],stage)
        stage.rename(target)
