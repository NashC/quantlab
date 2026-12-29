"""Measure trailing 252-session data quality on historical monthly decision dates."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

import duckdb

from quantlab import quality_snapshot as snap, rotation_dates
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.universe_returns import export

SERIES = "d82e574d3852881fc5f18a5a5205cca1c71353613f013841c4b748f61f192dd2"

# Use the session index, never the number of available positives. A missing endpoint
# can affect two adjacent pairs. Reasons are intentionally nonexclusive.
WINDOWS = """
WITH rolling_data AS (
  SELECT code, session AS signal, decision,
         count(*) OVER w AS n, count(reconstructed) OVER w AS built,
         count(adjusted) OVER w AS compared,
         countif('absent' IN (current_state,prior_state)) OVER w AS missing,
         countif('zero_volume' IN (current_state,prior_state)) OVER w AS zero_vol,
         countif(issue='blocked_action') OVER w AS blocked,
         countif(issue='unexplained') OVER w AS unexplained,
         countif(issue='rounding_possible') OVER w AS rounding_flags,
         countif(issue='backward_within_bp') OVER w AS cash_method,
         product(1+reconstructed) OVER w AS raw_growth,
         product(1+adjusted) OVER w AS adj_growth
  FROM batch JOIN calendar USING(session)
  WINDOW w AS (PARTITION BY code ORDER BY i RANGE BETWEEN 251 PRECEDING AND CURRENT ROW)
), audited AS (
  SELECT * EXCLUDE (decision,raw_growth,adj_growth),
         CASE WHEN built=252 AND n=252 THEN raw_growth-1 END AS economic_return,
         CASE WHEN compared=252 AND n=252 THEN adj_growth-1 END AS vendor_return,
         CASE WHEN n<>252 THEN 'short'
              WHEN built<>252 THEN 'broken'
              WHEN compared<>252 OR unexplained>0 THEN 'review'
              WHEN rounding_flags>0 THEN 'rounding'
              WHEN cash_method>0 THEN 'cash_method'
              ELSE 'within_bp' END AS status
  FROM rolling_data WHERE decision
)
SELECT *, (vendor_return-economic_return)*10000 AS difference_bp FROM audited
"""


def audit(db,release,files):
    with closing(sqlite3.connect((release/"replay.sqlite").as_uri()+"?mode=ro",uri=True)) as replay:
        targets = replay.execute("""SELECT code,signal,count(*) FROM targets
            WHERE scenario NOT IN ('SPY','QQQ') GROUP BY code,signal""").fetchall()
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    signals = {d for _,d,_ in targets}
    require(len(signals)==180 and signals<=set(days),"Invalid signal dates")
    db.execute("CREATE TABLE targets(code VARCHAR,signal DATE,uses INT, PRIMARY KEY(code,signal))")
    db.executemany("INSERT INTO targets VALUES (?,?,?)",targets)
    db.execute("""CREATE TABLE calendar AS SELECT session,row_number() OVER (ORDER BY session) AS i,
               session IN (SELECT DISTINCT signal FROM targets) AS decision
               FROM (SELECT unnest(?::DATE[]) AS session)""",[days])
    for j,file in enumerate(files):
        db.read_parquet(str(file)).create_view("batch",replace=True)
        db.execute(("INSERT INTO windows " if j else "CREATE TABLE windows AS ")+WINDOWS)
    db.execute("CREATE UNIQUE INDEX signal_key ON windows(code,signal)")
    require(db.execute("SELECT count(*) FROM targets ANTI JOIN windows USING(code,signal)").fetchone()[0]==0,
            "Target signal has no daily data")
    db.execute("""CREATE VIEW results AS SELECT *, coalesce(uses,0) AS target_count
        FROM windows LEFT JOIN targets USING(code,signal)""")


def summarize(db,where):
    rows = db.execute(f"""SELECT status,count(*),count(distinct code),sum(target_count),
            coalesce(countif(abs(difference_bp)>10),0) FROM results WHERE {where} GROUP BY status""").fetchall()
    return {s:dict(windows=n,codes=c,targets=t,over_10bp=b) for s,n,c,t,b in rows}


def build(release,key,source,out):
    snap.verify(release,key)
    require(snap.sha(source/"summary.json")==SERIES,"Different reconstruction")
    meta = json.loads((source/"summary.json").read_bytes())
    require(meta["snapshot"]==key,"Mismatched release")
    files = [source/f for f in meta["files"] if f.endswith(".parquet")]
    require(files and all(snap.sha(f)==meta["files"][f.name] for f in files),"Changed input")
    with duckdb.connect(":memory:",config={"threads":2}) as db:
        audit(db,release,files)
        export(db,"SELECT * EXCLUDE (uses) FROM results ORDER BY signal,code",out/"signals.parquet")
        export(db,"""SELECT * EXCLUDE (uses) FROM results WHERE target_count>0 AND
            (status NOT IN ('within_bp','cash_method') OR abs(difference_bp)>10)
            ORDER BY target_count DESC,signal,code""",out/"review.csv")
        export(db,"""SELECT code, count(*) AS windows, countif(n=252) AS full_length,
            count(economic_return) AS rebuilt, countif(missing>0) AS absent_windows,
            countif(zero_vol>0) AS zero_volume_windows, countif(cash_method>0) AS cash_windows,
            countif(target_count>0) AS selected_windows, sum(target_count) AS targets,
            countif(target_count>0 AND abs(difference_bp)>10) AS selected_over_10bp,
            max(abs(difference_bp)) FILTER (WHERE target_count>0) AS peak_selected_bp
            FROM results GROUP BY code ORDER BY selected_over_10bp DESC,targets DESC,code""",
            out/"by-code.csv")
        sensitivity = db.execute("""SELECT count(*),count(distinct code),sum(target_count),
            median(abs(difference_bp)),max(abs(difference_bp)) FROM results
            WHERE target_count>0 AND abs(difference_bp)>10""").fetchone()
        result = dict(snapshot=key,material_selected=dict(zip(
                      ("windows","codes","targets","median_absolute_bp","max_absolute_bp"),sensitivity)),series=SERIES,certified=False,all_windows=summarize(db,"true"),
                      selected=summarize(db,"target_count>0"))
    snap.verify(release,key)
    result["outputs"] = {p.name:snap.sha(p) for p in out.iterdir()}
    (out/"summary.json").write_bytes(json_bytes(result))
    print(result["all_windows"],result["selected"])


if __name__=="__main__":
    os.umask(0o077)
    release,key,series,path = sys.argv[1:]
    parent = snap.destination(Path(path).parent)
    target = parent/Path(path).name
    require(not target.exists() and not target.is_symlink(),"Choose a fresh destination")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"audit"
        stage.mkdir()
        build(Path(release).resolve(),key,Path(series),stage)
        stage.rename(target)
