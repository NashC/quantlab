"""Retrospective identity triage and trailing technical grades for the EODHD USD panel."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

import duckdb

from quantlab import economic_series, quality_snapshot as snap, rotation_dates
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.history_collisions import CHECKPOINT
from quantlab.universe_returns import export

ECONOMIC = "3999b3465fbe15cb9be7f0a3492219a42e88e480491fa620427aa2b1852a6e7b"
SIGNALS = "f92367e083b4e821992fba14c5c46750a95ab5d2a047f54814779f658b06068a"
PRIOR = "26125cc976f0c5e03407074f78c4ff06608a39aa38b18712bdd33f686872c151"


def verify_file(root,pin,name):
    require(snap.sha(root/"summary.json")==pin,"Different report")
    meta = json.loads((root/"summary.json").read_bytes())
    require(snap.sha(root/name)==meta["files" if "files" in meta else "outputs"][name],
            "Different report data")
    return meta


def registry(db,folder):
    with closing(sqlite3.connect((folder/"registry.sqlite").as_uri()+"?mode=ro",uri=True)) as reg:
        rows = reg.execute("""SELECT code,isin,name,venue,population,identity_status,security_id,
              (SELECT group_concat(reason,' | ') FROM exceptions e WHERE e.code=l.code)
              FROM listings l WHERE currency='USD' ORDER BY code""").fetchall()
    db.execute("""CREATE TABLE registry(code VARCHAR PRIMARY KEY,isin VARCHAR,name VARCHAR,venue VARCHAR,
        population VARCHAR,identity_status VARCHAR,security_id VARCHAR,reasons VARCHAR)""")
    db.executemany("INSERT INTO registry VALUES (?,?,?,?,?,?,?,?)",rows)
    require(db.execute("""SELECT count(*)=9044 AND count(DISTINCT code)=9044 AND
        bool_and(r.code IS NOT NULL AND c.code IS NOT NULL AND r.isin IS NOT DISTINCT FROM c.isin)
        FROM registry r FULL JOIN coverage c USING(code)""").fetchone()[0],"Directory mismatch")


# Purely retrospective. An overlap describes two feeds, never which side is correct.
IDENTITIES = """
WITH notes AS (
    SELECT code,count(*) AS peers,countif(same_stem) AS related_symbols,
        countif(evidence='shared_identifier') AS shared_history,
        countif(evidence IN ('price_only','price_and_volume','close_only')) AS other_matches,
        countif(evidence IN ('price_only','price_and_volume','close_only','shared_identifier')
            AND peer_asset<>'ETF') AS non_etf_matches
    FROM links GROUP BY code)
SELECT r.*,coalesce(peers,0) AS peers,coalesce(related_symbols,0) AS related_symbols,
    coalesce(shared_history,0) AS shared_history,coalesce(other_matches,0) AS other_matches,
    coalesce(non_etf_matches,0) AS non_etf_matches,h.status AS previous_status,h.reason AS history_note,
    CASE WHEN r.code IN ('HHH_old','ALTS_old','PLT_old','IVES_old','CPST_old','TTE_old','PRETN','GET')
              THEN 'mixed_or_nonfund'
         WHEN identity_status='quarantine' OR h.status='open' THEN 'existing_hold'
         WHEN other_matches>0 OR non_etf_matches>0 THEN 'overlap_review'
         WHEN h.status IS NOT NULL OR r.code='TIER' THEN 'event_review'
         WHEN shared_history>0 OR identity_status='alias_evidence' THEN 'alias_review'
         ELSE 'no_flag' END AS identity_screen
FROM registry r LEFT JOIN notes USING(code) LEFT JOIN history h USING(code)
"""

MONTHS = """
WITH flagged AS (
  SELECT s.code,s.signal,s.target_count,s.status,s.missing,s.zero_vol,s.blocked,s.unexplained,
         s.cash_method,s.rounding_flags,s.difference_bp,count(j.session) AS jumps
  FROM signals s JOIN calendar c ON s.signal=c.session
       LEFT JOIN jumps j ON s.code=j.code AND j.i BETWEEN c.i-251 AND c.i
  GROUP BY ALL)
SELECT *,CASE WHEN status='short' THEN 'short'
              WHEN status='broken' THEN 'broken'
              WHEN status='review' OR jumps>0 THEN 'review'
              WHEN status IN ('cash_method','rounding') OR abs(difference_bp)>10 THEN 'sensitive'
              ELSE 'consistent' END AS window_grade
FROM flagged
"""

GRADES = """
WITH by_code AS (
    SELECT code,count(*) AS windows,countif(window_grade='consistent') AS consistent,
           countif(window_grade='sensitive') AS sensitive,countif(window_grade='review') AS review,
           countif(window_grade='broken') AS broken,sum(target_count) AS targets,
           countif(target_count>0) AS selected_windows
    FROM months GROUP BY code),
extremes AS (SELECT code,count(*) AS large_moves FROM jumps GROUP BY code)
SELECT r.*,c.pairs,c.rebuilt,c.segments,c.longest,c.unexplained,c.backward,
       coalesce(e.large_moves,0) AS large_moves,coalesce(w.windows,0) AS windows,
       coalesce(w.consistent,0) AS consistent,coalesce(w.sensitive,0) AS sensitive,
       coalesce(w.review,0) AS review,coalesce(w.broken,0) AS broken,
       coalesce(w.selected_windows,0) AS selected_windows,coalesce(w.targets,0) AS targets,
       CASE WHEN r.identity_screen<>'no_flag' THEN 'identity_hold'
            WHEN coalesce(c.longest,0)<252 THEN 'insufficient'
            WHEN e.large_moves>0 OR c.unexplained>0 OR w.review>0 THEN 'return_review'
            WHEN c.pairs<>c.rebuilt THEN 'interrupted'
            WHEN w.sensitive>0 OR c.backward>0 THEN 'sensitive'
            ELSE 'consistent' END AS history_grade
FROM identities r JOIN coverage c USING(code) LEFT JOIN by_code w USING(code)
LEFT JOIN extremes e USING(code)
"""


def simultaneous(db,folder):
    with closing(sqlite3.connect((folder/"replay.sqlite").as_uri()+"?mode=ro",uri=True)) as replay:
        orders = replay.execute("""SELECT scenario,signal,code,fill,weight FROM targets
                     WHERE filled=1 AND scenario NOT IN ('SPY','QQQ')""").fetchall()
    db.execute("""CREATE TABLE orders(scenario VARCHAR,signal DATE,code VARCHAR,fill DATE,weight DOUBLE,
        PRIMARY KEY(scenario,signal,code))""")
    # Register in columns to avoid a separate insert transaction for every order.
    db.execute("""INSERT INTO orders SELECT unnest(?),unnest(?::DATE[]),unnest(?),unnest(?::DATE[]),
               unnest(?)""", [list(x) for x in zip(*orders)])
    db.execute("""CREATE TABLE together AS
        SELECT a.scenario,a.signal,a.fill,a.code,b.code AS peer,a.weight,b.weight AS peer_weight,
               a.weight+b.weight AS combined_weight,l.evidence
        FROM links l JOIN orders a ON a.code=l.code
        JOIN orders b ON b.code=l.peer AND a.scenario=b.scenario AND a.signal=b.signal AND a.fill=b.fill
        WHERE l.code<l.peer AND l.common_matches>=10""")
    db.execute("""CREATE TABLE overlap_audit AS
        WITH relevant AS MATERIALIZED (
          SELECT code,i,reconstructed FROM daily JOIN calendar USING(session)
          WHERE code IN (SELECT code FROM together UNION SELECT peer FROM together))
        SELECT t.*,count(*) AS comparable,countif(abs(a.reconstructed-b.reconstructed)<=0.0001)
               AS matching_bp,max(abs(a.reconstructed-b.reconstructed))*10000 AS max_gap_bp
        FROM together t JOIN calendar c ON c.session=t.signal
        JOIN relevant a ON a.code=t.code AND a.i BETWEEN c.i-251 AND c.i
        JOIN relevant b ON b.code=t.peer AND a.i=b.i
        WHERE a.reconstructed IS NOT NULL AND b.reconstructed IS NOT NULL
        GROUP BY ALL""")
    require(db.execute("""SELECT count(*)=(SELECT count(*) FROM together)
                        AND countif(comparable<>252)=0 FROM overlap_audit""").fetchone()[0],
            "Incomplete paired lookback")


def grade(folder,series,signals,old,links,pin,root):
    meta = economic_series.verify(series,ECONOMIC)
    key = meta["snapshot"]
    snap.verify(folder,key)
    require(verify_file(signals,SIGNALS,"signals.parquet")["snapshot"]==key and
            verify_file(old,PRIOR,"history-42.csv")["snapshot"]==key and
            verify_file(links,pin,"links.csv")["checkpoint"]==CHECKPOINT,"Mismatched source")
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    with duckdb.connect(":memory:",config={"threads":2}) as db:
        db.read_csv(str(series/"codes.csv"),all_varchar=True).create_view("raw_codes")
        db.execute("""CREATE VIEW coverage AS SELECT code,isin,pairs::BIGINT pairs,rebuilt::BIGINT rebuilt,
            segments::BIGINT segments,longest::BIGINT longest,unexplained::BIGINT unexplained,
            backward::BIGINT AS backward FROM raw_codes""")
        registry(db,folder)
        db.read_csv(str(links/"links.csv"),all_varchar=False).create_view("links")
        db.read_csv(str(old/"history-42.csv"),all_varchar=True).create_view("history")
        db.read_parquet(str(series/"series.parquet")).create_view("daily")
        db.read_parquet(str(signals/"signals.parquet")).create_view("signals")
        economic_series.calendar(db,days)
        db.execute("""CREATE TABLE jumps AS SELECT code,i,session,reconstructed,adjusted,issue
           FROM daily JOIN calendar USING(session) WHERE event='ordinary'
           AND (reconstructed>=1 OR reconstructed<=-0.5)""")
        db.execute("CREATE TABLE identities AS "+IDENTITIES)
        db.execute("CREATE TABLE months AS "+MONTHS)
        db.execute("CREATE TABLE grades AS "+GRADES)
        require(db.execute("""SELECT count(*)=9044 AND count(distinct code)=9044
            AND sum(targets)=98850 AND sum(selected_windows)=12825
            AND sum(windows)=(SELECT count(*) FROM signals) FROM grades""").fetchone()[0],
            "Incomplete grade join")
        export(db,"SELECT * FROM grades ORDER BY targets DESC,code",root/"grades.csv")
        export(db,"SELECT * FROM jumps ORDER BY code,session",root/"moves.csv")
        export(db,"SELECT * FROM months ORDER BY signal,code",root/"windows.parquet")
        export(db,"""SELECT m.*,g.identity_screen,g.history_grade FROM months m JOIN grades g USING(code)
            WHERE target_count>0 AND (identity_screen<>'no_flag' OR window_grade='review')
            ORDER BY target_count DESC,code,signal""",root/"selected-review.csv")
        simultaneous(db,folder)
        export(db,"SELECT * FROM overlap_audit ORDER BY signal,scenario,code,peer",root/"joint-fills.csv")
        stats = {"joint_fills":dict(zip(("pairs","scenarios","months","rows","fully_matched"),
            db.execute("""SELECT count(distinct (code,peer)),count(distinct scenario),count(distinct signal),
                       count(*),countif(matching_bp=252) FROM overlap_audit""").fetchone()))}
        for k in ("history_grade","identity_screen"):
            stats[k] = {v:dict(codes=n,selected=s,targets=t) for v,n,s,t in db.execute(
                f"SELECT {k},count(*),countif(targets>0),sum(targets) FROM grades GROUP BY 1").fetchall()}
        stats["windows"] = {v:dict(windows=n,selected=s,targets=t) for v,n,s,t in db.execute(
            "SELECT window_grade,count(*),countif(target_count>0),sum(target_count) FROM months GROUP BY 1").fetchall()}
    snap.verify(folder,key)
    result = dict(snapshot=key,series=ECONOMIC,signals=SIGNALS,prior=PRIOR,collisions=pin,stats=stats,
                  certified=False,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(stats)


if __name__=="__main__":
    os.umask(0o077)
    folder,series,signals,old,links,pin,path = sys.argv[1:]
    parent = snap.destination(Path(path).parent)
    target = parent/Path(path).name
    require(not target.exists() and not target.is_symlink(),"Use a fresh destination")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"grades"
        stage.mkdir()
        grade(Path(folder).resolve(),Path(series),Path(signals),Path(old),Path(links),pin,stage)
        stage.rename(target)
