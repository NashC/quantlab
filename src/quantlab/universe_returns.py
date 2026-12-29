"""Offline EODHD return reconstruction across USD listings in the US ETF directory."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import archive_catalog, coverage_review, quality_snapshot as snap
from quantlab import rotation_dates, world_trade_dates
from quantlab.codec import json_bytes
from quantlab.historian import require


def prepare(db, days):
    db.execute("""CREATE TEMP TABLE cal AS
        SELECT d, row_number() OVER (ORDER BY d) - 1 AS i,
               lag(d) OVER (ORDER BY d) AS prior
        FROM (SELECT unnest(?::DATE[]) d)""",[days])
    db.execute("""CREATE TEMP TABLE universe AS
        SELECT code,currency,isin FROM listings WHERE market='US'
        AND addressable AND asset_class='ETF'""")
    db.execute("CREATE UNIQUE INDEX unique_code ON universe(code)")
    db.execute("""CREATE TEMP TABLE feeds AS
        SELECT code,kind,id,sha256,source_rows FROM receipts JOIN universe USING(code)
        WHERE market='US' AND kind IN ('eod','div','splits')""")
    db.execute("CREATE UNIQUE INDEX single_feed ON feeds(code,kind)")
    require(db.execute("SELECT (SELECT count(*) FROM feeds)=3*count(*) FROM universe").fetchone()[0],
            "Incomplete receipts")
    db.execute("""CREATE TEMP TABLE events AS
        WITH raw AS (
          SELECT code,ex_date, 'cash' AS kind,
            CASE WHEN currency='USD' AND original_amount>0 THEN original_amount::DOUBLE END AS v
          FROM feeds JOIN distributions USING(id) WHERE kind='div'
          UNION ALL
          SELECT code,ex_date,'split',
            CASE WHEN a>0 AND b>0 AND isfinite(a) AND isfinite(b) AND a<>b THEN a/b END
          FROM (SELECT code,ex_date,
            try_cast(split_part(terms,'/',1) AS DOUBLE) a,
            try_cast(split_part(terms,'/',2) AS DOUBLE) b
            FROM feeds JOIN splits USING(id) WHERE kind='splits' AND
            length(string_split(terms,'/'))=2)
          UNION ALL
          SELECT code,ex_date,'split',NULL FROM feeds JOIN splits USING(id)
            WHERE kind='splits' AND length(string_split(terms,'/')) IS DISTINCT FROM 2)
        SELECT code,i,CASE WHEN count(*)<>1 OR min(ex_date)<>d THEN 'ambiguous'
          WHEN min(v) IS NULL THEN 'invalid' ELSE min(kind) END AS action,
          min(v) AS amount
        FROM raw JOIN cal ON ex_date>prior AND ex_date<=d GROUP BY code,i,d""")
    db.execute("CREATE TEMP TABLE windows(code VARCHAR,lo BIGINT,hi BIGINT)")


# Materialize only bounded batches under the archive reader's memory limit.
PAIRS = """
WITH bars AS (
  SELECT code,i,CASE WHEN count(*)<>1 THEN 'duplicate'
      WHEN bool_and(coalesce(low>0 AND low<=open_price AND low<=close_price
        AND high>=open_price AND high>=close_price AND volume>=0,false)) IS NOT TRUE THEN 'invalid'
      WHEN min(volume)=0 THEN 'zero_volume' ELSE 'traded' END AS state,
    min(close_price)::DOUBLE AS p,
    CASE WHEN count(*)=1 AND min(adjusted_close)>0 THEN min(adjusted_close)::DOUBLE END AS a,
    bool_and(adjusted_close=round(adjusted_close,4)) AS grid
  FROM feeds JOIN prices USING(id) JOIN cal ON session=d
  WHERE kind='eod' AND code IN (SELECT unnest(?)) GROUP BY code,i
), bounds AS (
  SELECT code,min(i) AS lo,max(i) AS hi FROM bars GROUP BY code
), expanded AS (
  SELECT code,unnest(range(lo,hi+1)) AS i FROM bounds
), daily AS (
  SELECT code,i,p,a,grid,coalesce(state,'absent') AS current_state,
         lag(coalesce(state,'absent')) OVER w AS prior_state,lag(p) OVER w AS p0,lag(a) OVER w AS a0,lag(grid) OVER w AS grid0,
         lag(i) OVER w AS prev
  FROM expanded LEFT JOIN bars USING(code,i)
  WINDOW w AS (PARTITION BY code ORDER BY i)
), gross AS (
  SELECT daily.code AS code,i,d AS session,windows.lo IS NOT NULL AS selected,
    coalesce(action,'ordinary') AS event, CASE WHEN action IN ('split','cash') THEN amount END AS value,
    current_state,prior_state,p0,p,a0,a,grid AND grid0 AS on_grid,
    CASE WHEN current_state NOT IN ('traded','zero_volume')
               OR prior_state NOT IN ('traded','zero_volume') THEN NULL
      WHEN action='cash' THEN (p+amount)/p0 WHEN action='split' THEN p*amount/p0
      WHEN action IS NULL THEN p/p0 END AS economic,
    CASE WHEN action='cash' AND p0>amount THEN p/(p0-amount) END AS backward,
    a/a0 AS vendor
  FROM daily JOIN cal USING(i) LEFT JOIN events USING(code,i)
  LEFT JOIN windows ON daily.code=windows.code AND i BETWEEN windows.lo AND windows.hi
  WHERE prev IS NOT NULL
)
SELECT code,session,selected,event,value,prior_state,current_state,
  CASE WHEN prior_state='traded' AND current_state='traded' THEN economic-1 END AS reconstructed,
  CASE WHEN prior_state='zero_volume' OR current_state='zero_volume'
       THEN economic-1 END AS indicative_only,
  vendor-1 AS adjusted,
  CASE WHEN prior_state='traded' AND current_state='traded' THEN (vendor-economic)*10000 END AS gap_bp,
  CASE WHEN prior_state<>'traded' OR current_state<>'traded' THEN 'missing_raw_pair'
       WHEN economic IS NULL THEN 'blocked_action'
       WHEN vendor IS NULL THEN 'missing_adjusted_pair'
       WHEN abs(vendor-economic)<=0.0001 THEN 'within_bp'
       WHEN abs(vendor-backward)<=0.0001 THEN 'backward_within_bp'
       WHEN event='ordinary' AND on_grid AND abs(a-economic*a0)<=0.00005*(1+economic)
         THEN 'rounding_possible'
       ELSE 'unexplained' END AS issue
FROM gross ORDER BY code,session
"""


def export(db,query,path,args=()):
    db.execute("COPY ("+query+") TO '"+str(path).replace("'","''")+
               ("' (FORMAT PARQUET, COMPRESSION ZSTD)" if path.suffix==".parquet"
                else "' (FORMAT CSV, HEADER)"),args)


def build(folder,key,root):
    manifest = snap.verify(folder,key)
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    names,active,_ = coverage_review.demand(folder,days)
    top = sorted(names,key=lambda c:(-names[c][-1],c))[:20]
    index = {d:i for i,d in enumerate(days)}
    with archive_catalog.verified_snapshot(world_trade_dates.DEFAULT_DATABASE,
            world_trade_dates.DEFAULT_QUALITY) as (db,(checkpoint,_)):
        require(checkpoint==manifest["checkpoint"],"Archive changed")
        prepare(db,days)
        codes = [r[0] for r in db.execute(
            "SELECT code FROM universe WHERE currency='USD' ORDER BY code").fetchall()]
        require(set(names)<=set(codes),"Selected name outside USD scope")
        spans = [(c,index[a]+1,index[b]) for c,indices in active.items()
                 for a,b,n in coverage_review.spans(days,indices) if n>1]
        db.executemany("INSERT INTO windows VALUES (?,?,?)",spans)
        export(db,"SELECT * FROM feeds ORDER BY code,kind",root/"receipts.csv")
        for i in range(0,len(codes),100):
            export(db,PAIRS,root/f"pairs-{i:05d}.parquet",[codes[i:i+100]])
        pattern = str(root/"pairs-*.parquet").replace("'","''")
        db.execute(f"CREATE TEMP VIEW pairs AS SELECT * FROM read_parquet('{pattern}')")
        db.execute("""CREATE TEMP TABLE stats AS SELECT code, count(*) AS pairs,
            count(reconstructed) AS reconstructed, count(indicative_only) AS indicative, count(gap_bp) AS compared,
            countif(selected) AS required, countif(selected AND reconstructed IS NOT NULL) AS rebuilt,
            countif(issue='missing_raw_pair') AS broken, countif(issue='blocked_action') AS blocked,
            countif(issue='backward_within_bp') AS backward, countif(issue='rounding_possible') AS rounding,
            countif(issue='unexplained') AS unexplained,
            countif(selected AND issue='unexplained') AS selected_unexplained
            FROM pairs GROUP BY code""")
        require(db.execute("SELECT sum(required) FROM stats").fetchone()[0]==sum(b-a+1 for _,a,b in spans),
                "Selected pair outside observed history")
        export(db,"""SELECT * FROM universe LEFT JOIN stats USING(code)
            ORDER BY selected_unexplained DESC,unexplained DESC,code""",root/"coverage.csv")
        export(db,"""SELECT * FROM pairs WHERE issue NOT IN ('within_bp','rounding_possible',
            'backward_within_bp') ORDER BY code,session""",root/"exceptions.csv")
        export(db,"""SELECT prior_state,current_state,count(*) AS pairs,count(distinct code) AS codes,
            countif(selected) AS required,count(indicative_only) AS indicative
            FROM pairs WHERE issue='missing_raw_pair' GROUP BY ALL ORDER BY pairs DESC""",
            root/"bar-states.csv")
        totals = {}
        for label,where,args in [("all","true",[]),("selected","selected",[]),
                                ("top20","selected AND code IN (SELECT unnest(?))",[top])]:
            totals[label] = {issue:dict(pairs=n,codes=k) for issue,n,k in db.execute(
                "SELECT issue,count(*),count(DISTINCT code) FROM pairs WHERE "+where+
                " GROUP BY issue",args).fetchall()}
        counts = db.execute("""SELECT count(*),sum(pairs),sum(reconstructed),sum(compared),
            sum(required),sum(rebuilt),countif(reconstructed>0),sum(indicative),countif(indicative>0) FROM stats""").fetchone()
    snap.verify(folder,key)
    result = dict(snapshot=key,usd_codes=len(codes),first=days[0],last=days[-1],certified=False,
                  counts=dict(zip(("codes_with_pairs","pairs","reconstructed","compared",
                                   "selected","selected_rebuilt","codes_rebuilt","indicative","codes_indicative"),counts)),
                  totals=totals,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result["counts"],totals)


if __name__=="__main__":
    os.umask(0o077)
    source,key,out = sys.argv[1:]
    parent = snap.destination(Path(out).parent)
    target = parent/Path(out).name
    require(not target.exists() and not target.is_symlink(),"Choose a new location")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"series"
        stage.mkdir()
        build(Path(source).resolve(),key,stage)
        stage.rename(target)
