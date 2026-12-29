"""Retrospective monthly screening of the EODHD recovery. No live investability claims."""
from pathlib import Path
import sys

import duckdb
import exchange_calendars as xc

from quantlab import history_grades, rotation_dates, universe_returns, window_quality
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.normalization_review import CONFIG, PIN, dates, frozen, publish, snap
from quantlab.universe_returns import export

GRADES="b8b5a188cd6ad9d5aff212f0ce2b2ac73a0d034909118a16fe54fe74494f77ec"
RECOVERY="a709f98f1590c6168de954ecdd0da9fb380db8b0bc4cc28a14e5b0acc9b6a5fe"


def schedule(market):
    if market=="US":
        days=rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    else:
        require(market=="TO","Unknown calendar")
        days=[str(d.date()) for d in xc.get_calendar("XTSE",start="2009-12-01",end="2025-12-31").sessions]
    signals=[day for day,nxt in zip(days,days[1:]) if day[:7]!=nxt[:7] and nxt>="2011-01-01"]
    require(len(signals)==180 and days.index(signals[0])>=252,"Short calendar")
    return days,signals


def prepare(db,market,n):
    days,signals=schedule(market)
    db.execute("""CREATE OR REPLACE TEMP TABLE calendar AS
        SELECT session,row_number() OVER (ORDER BY session) AS i,
        session IN (SELECT unnest(?::DATE[])) AS decision FROM (SELECT unnest(?::DATE[]) AS session)""",
        [signals,days])
    db.execute("""CREATE OR REPLACE TEMP TABLE cal AS
        SELECT session AS d,i,lag(session) OVER (ORDER BY i) AS prior FROM calendar""")
    db.execute("""CREATE OR REPLACE TEMP TABLE feeds AS
        SELECT r.id,r.kind,r.code,r.market,l.currency FROM receipts r JOIN affected a USING(market,code)
        JOIN listings l USING(market,code) WHERE r.id<=? AND l.id<=? AND r.market=?
        AND r.kind IN ('eod','div','splits')""",[n,n,market])
    codes=[r[0] for r in db.execute("SELECT code FROM feeds WHERE kind='eod' ORDER BY code").fetchall()]
    require(db.execute("""SELECT count(*)=count(DISTINCT(code,kind)) AND count(*)=3*?
        AND count(DISTINCT code)=? FROM feeds""",[len(codes),len(codes)]).fetchone()[0],
        "Ambiguous listings or missing feeds")
    require(not db.execute("SELECT 1 FROM rejects JOIN feeds USING(id) WHERE kind<>'eod' LIMIT 1").fetchone(),
            "Unreviewed action rejects")
    db.execute("""CREATE OR REPLACE TEMP TABLE events AS
        WITH raw AS (
        SELECT code,ex_date,'cash' AS kind,
            CASE WHEN d.currency=f.currency AND d.original_amount>0 THEN d.original_amount::DOUBLE END AS v
            FROM distributions d JOIN feeds f USING(id) WHERE kind='div'
        UNION ALL
        SELECT code,ex_date,'split',CASE WHEN a>0 AND b>0 AND a<>b AND isfinite(a) AND isfinite(b)
            AND parts=2 THEN a/b END FROM (
            SELECT code,ex_date,try_cast(split_part(terms,'/',1) AS DOUBLE) a,
            try_cast(split_part(terms,'/',2) AS DOUBLE) b,len(string_split(terms,'/')) parts
            FROM splits JOIN feeds USING(id) WHERE kind='splits'))
        SELECT code,i,CASE WHEN count(*)<>1 OR min(ex_date)<>d THEN 'ambiguous'
            WHEN min(v) IS NULL THEN 'invalid' ELSE min(kind) END AS action,min(v) AS amount
        FROM raw JOIN cal ON ex_date>prior AND ex_date<=d GROUP BY code,i,d""")
    db.execute("""CREATE OR REPLACE TEMP TABLE raw_bars AS
        SELECT id,session,open_price,high,low,close_price,adjusted_close::DOUBLE AS adjusted_close,volume
        FROM prices JOIN feeds USING(id) WHERE kind='eod' AND session BETWEEN ? AND ?""",[days[0],days[-1]])
    return codes


def assess(db,market,codes,overlay):
    query="SELECT * FROM raw_bars"
    if overlay:
        query+=""" UNION ALL SELECT id,session,open_price,high,low,close_price,
            adjusted_close::DOUBLE,volume FROM recovered WHERE market=?"""
    db.execute("CREATE OR REPLACE TEMP TABLE panel AS "+query,[market] if overlay else [])
    db.execute("CREATE OR REPLACE TEMP TABLE batch AS "+
               universe_returns.PAIRS.replace("JOIN prices USING(id)", "JOIN panel USING(id)"),[codes])
    db.execute("""CREATE OR REPLACE TEMP TABLE jumps AS SELECT code,i,session FROM batch JOIN calendar USING(session)
               WHERE event='ordinary' AND (reconstructed>=1 OR reconstructed<=-0.5)""")
    db.execute("CREATE OR REPLACE TEMP TABLE signals AS SELECT *,0 AS target_count FROM ("+
               window_quality.WINDOWS+")")
    db.execute("CREATE OR REPLACE TEMP TABLE months AS "+history_grades.MONTHS)
    db.execute("""INSERT INTO assessments SELECT ?,?,code,signal,coalesce(window_grade,'unavailable'),
               coalesce(built,0),coalesce(compared,0),months.blocked,months.unexplained,jumps,economic_return,vendor_return
               FROM (SELECT unnest(?) AS code) CROSS JOIN
               (SELECT session AS signal FROM calendar WHERE decision)
               LEFT JOIN months USING(code,signal) LEFT JOIN signals USING(code,signal)""",
               [market,overlay,codes])


def run(base,root):
    grades=base/"history-grades-v2"
    recovery=base/"recovery-v1"
    for name in ("grades.csv","windows.parquet"):
        history_grades.verify_file(grades,GRADES,name)
    history_grades.verify_file(recovery,RECOVERY,"prices.parquet")
    with duckdb.connect(str(dates.DEFAULT_DATABASE),read_only=True,config=CONFIG) as db:
        db.begin()
        n=frozen(db,base/"archive-splits-next")
        db.execute("CREATE TEMP TABLE recovered AS FROM read_parquet(?)",[str(recovery/"prices.parquet")])
        db.execute("CREATE TEMP TABLE prior_months AS FROM read_parquet(?)",[str(grades/"windows.parquet")])
        db.execute("CREATE TEMP TABLE grades AS FROM read_csv(?,all_varchar=true)",[str(grades/"grades.csv")])
        db.execute("CREATE TEMP TABLE affected AS SELECT DISTINCT market,code FROM recovered")
        db.execute("CREATE TEMP TABLE windows(code VARCHAR,lo BIGINT,hi BIGINT)")
        db.execute("""CREATE TEMP TABLE assessments(market VARCHAR,overlay BOOLEAN,code VARCHAR,signal DATE,
            grade VARCHAR,built INTEGER,compared INTEGER,blocked INTEGER,unexplained INTEGER,jumps INTEGER,
            economic_return DOUBLE,vendor_return DOUBLE)""")
        for market in ("TO","US"):
            codes=prepare(db,market,n)
            for overlay in (False,True):
                assess(db,market,codes,overlay)
        db.execute("""CREATE TEMP TABLE comparison AS
            SELECT a.market,a.code,a.signal,coalesce(g.identity_screen,'outside_universe') AS identity_screen,
              g.reasons,a.grade AS baseline,b.grade AS overlay,a.built AS base_pairs,b.built AS new_pairs,
              a.compared AS base_compared,b.compared AS new_compared,b.blocked,b.unexplained,b.jumps,
              a.economic_return AS base_return,b.economic_return AS overlay_return,
              a.vendor_return AS base_adjusted,b.vendor_return AS overlay_adjusted
            FROM assessments a JOIN assessments b USING(market,code,signal)
            LEFT JOIN grades g ON a.code=g.code AND a.market='US'
            WHERE NOT a.overlay AND b.overlay""")
        require(db.execute("""SELECT count(*)=222*180 AND count(DISTINCT (market,code,signal))=222*180
            AND countif(identity_screen='existing_hold')=720 AND countif(identity_screen='outside_universe')=218*180
            FROM comparison""").fetchone()[0],"Unexpected recovery universe")
        require(not db.execute("""SELECT 1 FROM comparison c LEFT JOIN prior_months p USING(code,signal)
            WHERE c.identity_screen='existing_hold' AND
            (c.baseline<>coalesce(p.window_grade,'unavailable') OR p.target_count>0) LIMIT 1""").fetchone(),
            "Baseline signal mismatch")
        export(db,"SELECT * FROM comparison ORDER BY market,code,signal",root/"recovered.parquet")
        export(db,"""SELECT market,code,identity_screen,reasons,countif(base_pairs=252) AS base_rebuilt,
            countif(new_pairs=252) AS overlay_rebuilt,countif(base_compared=252) AS base_vendor,
            countif(new_compared=252) AS overlay_vendor,countif(baseline='consistent') AS base_consistent,
            countif(overlay='consistent') AS overlay_consistent,countif(overlay='sensitive') AS overlay_sensitive,
            countif(overlay='review') AS overlay_review,countif(new_pairs>base_pairs) AS improved
            FROM comparison GROUP BY ALL ORDER BY market,code""",root/"by-code.csv")
        db.execute("""CREATE TEMP TABLE universe_grid AS WITH combined AS (
            SELECT g.code,c.session AS signal,g.identity_screen,coalesce(p.window_grade,'unavailable') AS baseline,
            coalesce(x.overlay,p.window_grade,'unavailable') AS overlay
            FROM grades g CROSS JOIN (SELECT session FROM calendar WHERE decision) c
            LEFT JOIN prior_months p ON p.code=g.code AND p.signal=c.session
            LEFT JOIN comparison x ON x.market='US' AND x.code=g.code AND x.signal=c.session)
            SELECT *,identity_screen='no_flag' AND baseline='consistent' AS base_pass,
                identity_screen='no_flag' AND overlay='consistent' AS overlay_pass
            FROM combined""")
        require(db.execute("""SELECT count(*)=9044*180 AND countif(base_pass<>overlay_pass)=0
                FROM universe_grid""").fetchone()[0],"Universe mismatch")
        export(db,"SELECT * FROM universe_grid ORDER BY signal,code",root/"etf-windows.parquet")
        export(db,"""SELECT signal,count(*) AS listings,countif(base_pass) AS baseline_pass,
            countif(overlay_pass) AS overlay_pass,countif(baseline<>overlay) AS grade_changes
            FROM universe_grid GROUP BY signal ORDER BY signal""",root/"monthly.csv")
        totals=db.execute("""SELECT countif(base_pass),countif(overlay_pass),countif(baseline<>overlay),
            countif(overlay_pass<>base_pass) FROM universe_grid""").fetchone()
        counts=db.execute("""SELECT countif(base_pairs=252),countif(new_pairs=252),
            countif(base_compared=252),countif(new_compared=252),countif(new_pairs>base_pairs),
            countif(baseline='consistent'),countif(overlay='consistent') FROM comparison""").fetchone()
    result=dict(parent=PIN,grades=GRADES,recovery=RECOVERY,certified=False,applied=0,
                etfs=dict(zip(("base_pass","overlay_pass","grade_changes","pass_changes"),totals)),
                recovered=dict(zip(("base_rebuilt","overlay_rebuilt","base_vendor","overlay_vendor",
                                    "improved","base_consistent","overlay_consistent"),counts)),
                files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result)


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda stage:run(base,stage))
