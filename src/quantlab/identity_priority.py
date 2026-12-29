"""Separate signal evidence from after-the-fact portfolio and exit review."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import duckdb
import pandas as pd

from quantlab.historical_peers import CALENDAR, checked, json_bytes, publish, require, snap, export
from quantlab.peer_validation import PEERS

VERIFIED="2abc3a2c8a499a815e91cd8a062c07fb04be752af790d6dc541154bd1202ddf5"
TAILS="c7908c97f1e52edd3ea439c3fa90049549c001e8c97ba85477177e8763164345"
STUDY="a87c2e0c5f62708acb3c1297e4fa2454166f380f3b61f56013b897cd342fa68c"

CASH="""
CASE WHEN next_valid IS NOT NULL THEN 'later_quote'
     WHEN near_mark=0 THEN 'no_near_mark_cash'
     WHEN candidate_date=last_valid THEN 'same_day_double_count_risk'
     WHEN candidate_payment IS NULL OR candidate_payment<candidate_date THEN 'payment_timing_review'
     WHEN later_splits>0 OR later_cash<>1 OR post_cash>0 THEN 'other_action_review'
     ELSE 'isolated_distribution_review' END
"""


def run(base,study,root):
    snap.verify(study,STUDY)
    pins={"peers-v1":PEERS,"peer-check-v2":VERIFIED,"terminal-v1":TAILS,"calendar-v1":CALENDAR}
    for name,pin in pins.items():
        checked(base/name,pin)
    with closing(sqlite3.connect((study/"replay.sqlite").as_uri()+"?mode=ro",uri=True)) as conn:
        targets=pd.read_sql_query("SELECT scenario,signal,planned,fill,code,weight,filled FROM targets",conn)
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB"}) as db:
        db.register("targets",targets)
        db.read_parquet(str(base/"peer-check-v2/verified.parquet")).create_view("leads")
        db.execute("CREATE TEMP VIEW pairs AS SELECT * FROM leads WHERE relative_days>=60")
        db.read_parquet(str(base/"terminal-v1/tails.parquet")).create_view("tails")
        db.read_parquet(str(base/"calendar-v1/result.parquet")).create_view("calendar")
        db.execute("""CREATE TEMP TABLE directed AS
            SELECT signal,code,peer,finding,peer_candidate FROM pairs UNION ALL
            SELECT signal,peer,code,finding,candidate FROM pairs WHERE peer_etf""")
        db.execute("""CREATE TEMP TABLE enhanced AS WITH flags AS (
            SELECT code,signal::DATE AS day,count(*) peers,countif(peer_candidate) competing_peers,
              countif(finding='action_difference') differences,countif(finding='ohlcv_match') corroborated
            FROM directed GROUP BY code,day)
            SELECT c.*,coalesce(peers,0) peer_count,coalesce(competing_peers,0) competing_peers,
              coalesce(differences,0) action_differences,coalesce(corroborated,0) ohlcv_agreements
            FROM calendar c LEFT JOIN flags f ON c.code=f.code AND c.signal=f.day""")
        require(db.execute("""SELECT count(*)=1628100 AND countif(research_authorized)=0 AND
             countif(evidence_state='quote_overlap' AND competing_peers=0)=0 FROM enhanced""").fetchone()[0],
             "Calendar mismatch")
        db.execute("""CREATE TEMP TABLE held AS SELECT *,lead(planned::DATE,1,DATE '2026-01-01')
            OVER (PARTITION BY scenario ORDER BY planned) next_plan FROM
            (SELECT DISTINCT scenario,planned FROM targets)""")
        db.execute("""CREATE TEMP TABLE exposure AS SELECT t.*,h.next_plan,e.peer_count,e.competing_peers,
            e.action_differences,e.ohlcv_agreements,s.finding AS tail_finding,s.last_valid,
            (t.filled=1 AND t.fill::DATE<=s.last_valid AND s.last_valid<h.next_plan) AS terminal_window
            FROM targets t JOIN held h USING(scenario,planned) JOIN enhanced e
            ON e.signal=t.signal::DATE AND e.code=t.code LEFT JOIN tails s ON s.code=t.code""")
        require(db.execute("SELECT count(*)=99210 AND count(DISTINCT code)=999 FROM exposure").fetchone()[0],
                "Lost portfolio evidence")
        db.execute("""CREATE TEMP TABLE joint AS SELECT a.scenario,a.signal,a.fill,a.code,b.code AS peer,
            a.weight+b.weight AS combined_weight,p.finding,p.ohlcv,p.action_dates,p.matching_actions
            FROM pairs p JOIN targets a ON a.signal=p.signal AND a.code=p.code
            JOIN targets b ON b.scenario=a.scenario AND b.signal=a.signal AND b.code=p.peer
            WHERE a.filled=1 AND b.filled=1 AND a.fill=b.fill""")
        db.execute("""CREATE TEMP TABLE priority AS WITH events AS (
            SELECT code,countif(filled=1) fills,countif(terminal_window) terminal_windows,
              countif(filled=1 AND peer_count>0) overlapping_fills FROM exposure GROUP BY code)
            SELECT s.code,s.finding,s.last_valid,s.last_price,s.next_valid,s.eligible_signals,
            coalesce(fills,0) fills,coalesce(terminal_windows,0) terminal_windows,
            coalesce(overlapping_fills,0) overlapping_fills,s.candidate_date,s.candidate_amount,
            s.candidate_payment,s.proceeds_verified,"""+CASH+""" AS cash_review
            FROM tails s LEFT JOIN events e USING(code)""")
        for name,query in {"calendar.parquet":"SELECT * FROM enhanced ORDER BY signal,code",
                "portfolio.parquet":"SELECT * FROM exposure ORDER BY scenario,planned,code",
                "joint.csv":"SELECT * FROM joint ORDER BY signal,scenario,code",
                "exits.csv":"SELECT * FROM priority ORDER BY terminal_windows DESC,fills DESC,eligible_signals DESC,code"}.items():
            export(db,query,root/name)
        metrics={}
        for key,query in {
            "fills":"SELECT count(*) n,count(DISTINCT code) symbols,countif(peer_count>0) overlap,countif(action_differences>0) conflicts,countif(ohlcv_agreements>0) corroborated FROM exposure WHERE filled=1",
            "joint":"SELECT count(*) n,count(DISTINCT (code,peer)) pairs,countif(finding='action_difference') conflicts FROM joint",
            "tails":"SELECT count(*) n,countif(fills>0) previously_held,countif(terminal_windows>0) final_window,countif(terminal_windows>0 AND next_valid IS NULL) no_later_quote FROM priority",
            "cash":"SELECT cash_review,count(*) n,countif(terminal_windows>0) final_window FROM priority GROUP BY 1 ORDER BY 1"
        }.items():
            metrics[key]=db.execute(query).fetchdf().to_dict("records")
        print(metrics)
        (root/"summary.json").write_bytes(json_bytes(dict(parents=pins,study=STUDY,metrics=metrics,
            certified=False,files={p.name:snap.sha(p) for p in root.iterdir()})))


if __name__=="__main__":
    base,study,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,study.resolve(),root))
