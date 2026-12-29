"""Retrospective diagnostics for canonical return disagreements, never a correction feed."""
from pathlib import Path
import sys

import duckdb

from quantlab.canonical_panel import attach, MASTER
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.normalization_review import publish,snap
from quantlab.universe_returns import export

RETURNS="2420a8850c33406a061bf9fa227aad9137b397d088d88961590aa3449f90d78e"

# Bound a constant adjustment multiplier under rounding to nearest 0.0001.
# With only raw prices rounded, p1-g*p0 is bounded by half a tick times
# (1+g). With both series rounded compare the extreme cross products.
DIAGNOSE="""
WITH measures AS (
    SELECT *, (vendor-economic)*10000 AS gap_bp, close_price/prev_close AS raw_growth,
        close_price=round(close_price,4) AND prev_close=round(prev_close,4) AS raw_grid,
        adjusted_close=round(adjusted_close,4) AND prev_adj=round(prev_adj,4) AS adj_grid,
        (vendor+1)*prev_close-close_price AS implied_cash,
        adjusted_close=999999.9999 OR prev_adj=999999.9999 AS ceiling,
        adjusted_close=prev_adj AS flat_adjusted,
        close_price=prev_close AS flat_raw
    FROM pairs
), tests AS (
    SELECT *, action=0 AND raw_grid AND abs(implied_cash)<=.00005*(2+vendor) AS raw_precision,
        action=0 AND raw_grid AND adj_grid AND
        abs(adjusted_close*prev_close-prev_adj*close_price)
            <=.00005*(adjusted_close+prev_adj+close_price+prev_close) AS joint_precision,
        action<>0 AND abs(raw_growth-(vendor+1))<=.0001 AS tracks_raw,
        action=1 AND alternate>0 AND alternate<>amount AND
        (abs((close_price+alternate)/prev_close-(1+vendor))<=.0001 OR
        (prev_close>alternate AND abs(close_price/(prev_close-alternate)-(1+vendor))<=.0001))
            AS alternate_amount,
        action<>0 AND adj_grid AND abs(adjusted_close-(economic+1)*prev_adj)
            <=.00005*(2+economic) AS action_precision
    FROM measures
)
SELECT *, CASE
    WHEN ceiling THEN 'adjusted_ceiling_signature'
    WHEN raw_precision THEN 'raw_rounding_possible'
    WHEN joint_precision THEN 'joint_rounding_possible'
    WHEN action_precision THEN 'action_rounding_possible'
    WHEN flat_adjusted THEN 'flat_adjusted'
    WHEN action=1 AND tracks_raw THEN 'cash_tracks_raw'
    WHEN action=2 AND tracks_raw THEN 'split_tracks_raw'
    WHEN alternate_amount THEN 'alternate_cash_matches'
    WHEN action=1 THEN 'cash_conflict'
    WHEN action=2 THEN 'split_conflict'
    WHEN flat_raw THEN 'flat_raw'
    ELSE 'ordinary_residual' END AS signature
FROM tests
"""

# Require unique reciprocal matches. Restrict to discrepancies so a nearby
# legitimate posted adjustment can never be duplicated by this diagnostic.
PAIRS="""
WITH candidates AS (
    SELECT d.id,d.ordinal AS posted,o.ordinal AS other,d.action,
      count(*) OVER (PARTITION BY d.id,d.ordinal) AS n_posted,
      count(*) OVER (PARTITION BY o.id,o.ordinal) AS n_other
    FROM diagnosed d JOIN diagnosed o ON d.id=o.id
      AND abs(d.session-o.session) BETWEEN 1 AND 7
    WHERE d.signature IN ('cash_tracks_raw','split_tracks_raw') AND
      o.signature IN ('ordinary_residual','flat_raw') AND (
        (d.action=2 AND abs(o.raw_growth*d.amount-(1+o.vendor))<=.0001) OR
        (d.action=1 AND (abs(o.implied_cash-d.amount)/o.prev_close<=.0001 OR
        (o.prev_close>d.amount AND abs(o.close_price/(o.prev_close-d.amount)-(1+o.vendor))<=.0001))))
), unique_pairs AS (SELECT * FROM candidates WHERE n_posted=1 AND n_other=1)
SELECT id,posted AS ordinal,other AS partner,action AS linked_action FROM unique_pairs
UNION ALL SELECT id,other,posted,action FROM unique_pairs
"""


def classify(db):
    db.execute("CREATE TEMP TABLE diagnosed AS "+DIAGNOSE)
    db.execute("CREATE TEMP TABLE paired AS "+PAIRS)
    db.execute("""CREATE TEMP VIEW classified AS
        SELECT d.*,p.partner,CASE linked_action WHEN 1 THEN 'cash_timing_candidate'
               WHEN 2 THEN 'split_timing_candidate' ELSE signature END AS cause
        FROM diagnosed d LEFT JOIN paired p USING(id,ordinal)""")


def run(base,root):
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB",
            "temp_directory":str(root.parent/"spill")}) as db:
        doc=attach(db,base,RETURNS)
        db.execute("""CREATE TEMP TABLE suspect AS SELECT * FROM daily WHERE status=12""")
        db.execute("""CREATE TEMP TABLE neighbors AS SELECT s.*,p.session AS prior_session,
            p.close_price AS prev_close,p.adjusted_close AS prev_adj,p.recovered AS prior_recovered
            FROM daily p JOIN suspect s ON p.id=s.id AND p.ordinal=s.ordinal-1""")
        db.execute("""CREATE TEMP TABLE pairs AS
            SELECT n.id,n.ordinal,n.session,n.prior_session,n.prev_close,n.prev_adj,n.close_price,
                n.adjusted_close,n.action,n.vendor,n.economic,n.recovered,n.prior_recovered,
                a.amount,d.adjusted_amount::DOUBLE AS alternate
            FROM neighbors n LEFT JOIN actions a ON n.id=a.id AND n.session=a.ex_date
            LEFT JOIN distributions d ON n.id=d.eod_id AND n.session=d.ex_date""")
        n=doc["counts"]["unexplained"]
        require(n==872044 and db.execute("""SELECT count(*)=count(DISTINCT(id,ordinal)) AND count(*)=?
            AND bool_and(coalesce(prior_session<session AND abs(economic-vendor)>.0001 AND
            abs((adjusted_close/prev_adj-1)-vendor)<1e-10 AND
            abs((CASE action WHEN 0 THEN close_price WHEN 1 THEN close_price+amount
                    WHEN 2 THEN close_price*amount END /prev_close-1)-economic)<1e-10,false))
            FROM pairs""",[n]).fetchone()[0],"Changed population or inconsistent pair")
        classify(db)
        db.execute("""CREATE TEMP VIEW report AS SELECT c.*,i.market,i.code,i.asset_class,i.currency,
             i.identity_status,i.listing_id,i.security_id,false AS approved FROM classified c
             JOIN instruments i USING(id)""")
        require(db.execute("""SELECT count(*)=count(DISTINCT(id,ordinal)) AND count(*)=?
            AND countif(approved OR cause IS NULL)=0 FROM report""",[n]).fetchone()[0],"Lost or duplicated rows")
        export(db,"SELECT * FROM report ORDER BY id,ordinal",root/"causes.parquet")
        export(db,"""SELECT market,asset_class,action,cause,count(*) AS discrepancies,
            count(distinct id) AS histories,countif(abs(gap_bp)>100) AS over_100bp,
            median(abs(gap_bp)) AS median_abs_bp,countif(identity_status='quarantine') AS held_identity,
            countif(recovered OR prior_recovered) AS recovered_pair FROM report
            GROUP BY ALL ORDER BY 1,2,3,4""",root/"breakdown.csv")
        export(db,"""SELECT market,code,id,cause,count(*) AS discrepancies,min(session) AS first_day,
            max(session) AS last_day,max(abs(gap_bp)) AS peak_abs_bp FROM report
            GROUP BY ALL ORDER BY 5 DESC,1,2,3,4""",root/"by-history.csv")
        counts=dict(db.execute("SELECT cause,count(*) FROM report GROUP BY cause").fetchall())
        etf=dict(db.execute("""SELECT cause,count(*) FROM report WHERE market='US' AND currency='USD'
              AND asset_class='ETF' GROUP BY cause""").fetchall())
        histories=db.execute("SELECT count(DISTINCT id) FROM report").fetchone()[0]
    result=dict(returns=RETURNS,master=MASTER,rows=n,histories=histories,causes=counts,usd_etfs=etf,
                applied=0,certified=False,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result)


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda stage:run(base,stage))
