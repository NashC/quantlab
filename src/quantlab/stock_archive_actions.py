"""US common stock exception inventory on the caller's verified archive snapshot.

classify(db) requires unique stock_scope(code) and stock_bars(code, session DATE,
close_price, adjusted_close, valid) from stock_archive_screen. All output is temporary.
NO_ACTIONS means none reported in this interval. It does not certify a negative
history. Even perfectly explained actions require issuer and identity review.
"""
from quantlab import stock_long_actions
from quantlab.historian import require

# Preserve full endpoint coverage before clipping the date range. Check dates as
# ISO text since try_cast alone accepts partial dates and timestamp suffixes.
_PREPARE = """
CREATE OR REPLACE TEMP TABLE sa_receipts AS
SELECT id, code, kind, source_rows, intake_state, issues, job, sha256
FROM receipts JOIN stock_scope USING(code)
WHERE market='US' AND kind IN ('div','splits');

CREATE OR REPLACE TEMP TABLE sa_raw AS
SELECT r.id,r.code,r.kind,ordinal,ex_date,original_amount::DOUBLE AS cash, NULL::DOUBLE AS ratio,
       (currency='USD' AND original_amount>0 AND isfinite(original_amount::DOUBLE) AND
        declared=try_cast(declared AS DATE)::VARCHAR AND try_cast(declared AS DATE)<=ex_date AND
        recorded=try_cast(recorded AS DATE)::VARCHAR AND try_cast(recorded AS DATE)>=ex_date AND
        payable=try_cast(payable AS DATE)::VARCHAR AND
        try_cast(payable AS DATE)>=try_cast(recorded AS DATE)) IS TRUE AS terms_ok
FROM distributions JOIN sa_receipts r USING(id) WHERE r.kind='div'
UNION ALL
SELECT r.id,r.code,r.kind,ordinal,ex_date,NULL::DOUBLE,n/d,
       (regexp_full_match(terms,'[0-9]+([.][0-9]+)?/[0-9]+([.][0-9]+)?')
        AND n>0 AND d>0 AND n<>d AND isfinite(n) AND isfinite(d)
        AND n/d>0 AND isfinite(n/d) AND n/d<>1) IS TRUE
FROM (SELECT *,try_cast(split_part(terms,'/',1) AS DOUBLE) n,
               try_cast(split_part(terms,'/',2) AS DOUBLE) d FROM splits)
JOIN sa_receipts r USING(id) WHERE r.kind='splits';

CREATE OR REPLACE TEMP TABLE sa_intake AS
WITH stats AS (
    SELECT id,count(*) n,count(DISTINCT ordinal) ords,min(ordinal) lo,max(ordinal) hi,
           count(ex_date) dated FROM sa_raw GROUP BY id
), per_endpoint AS (
    SELECT s.code,k.kind,count(r.id) copies,max(r.source_rows) AS rows_seen,
      bool_and(coalesce(n,0)=source_rows AND
        (source_rows=0 OR (ords=n AND lo=0 AND hi=n-1 AND dated=n)) AND
        job=k.kind||' US '||s.code AND regexp_full_match(sha256,'[a-f0-9]{64}') AND
        ((source_rows>0 AND intake_state='STORED' AND try(json(issues))='{}') OR
         (source_rows=0 AND intake_state='REVIEW' AND try(json(issues))='{"empty":1}'))
        AND bad.id IS NULL) AS ok
    FROM stock_scope s CROSS JOIN (VALUES ('div'),('splits')) k(kind)
    LEFT JOIN sa_receipts r ON s.code=r.code AND k.kind=r.kind
    LEFT JOIN stats t ON t.id=r.id
    LEFT JOIN (SELECT DISTINCT id FROM rejects) bad ON bad.id=r.id
    GROUP BY s.code,k.kind
)
SELECT code,count(*) FILTER (copies<>1 OR ok IS NOT TRUE) receipt_errors,
       count(*) FILTER (copies=1 AND ok AND rows_seen=0) empty_endpoints
FROM per_endpoint GROUP BY code;

CREATE OR REPLACE TEMP TABLE sa_events AS
SELECT code,ex_date AS session,count(*) FILTER(kind='div') dividends,
       count(*) FILTER(kind='splits') splits,count(*) FILTER(NOT terms_ok) missing_terms,
       count(*)>1 AS overlap,max(cash) AS cash,max(ratio) AS ratio
FROM sa_raw WHERE ex_date BETWEEN (SELECT min(session) FROM sa_calendar)
                             AND (SELECT max(session) FROM sa_calendar)
GROUP BY code,ex_date;
DROP TABLE sa_raw;
DROP TABLE sa_receipts;

CREATE OR REPLACE TEMP TABLE stock_action_exceptions (
    code VARCHAR,session DATE,missing_terms BIGINT,overlap BOOLEAN,
    missing_mark BOOLEAN,residual_bp DOUBLE,invalid_basis BOOLEAN
);
CREATE OR REPLACE TEMP TABLE sa_totals (
    code VARCHAR,dividends BIGINT,splits BIGINT,missing_terms BIGINT,"overlaps" BIGINT,
    unexplained BIGINT,missing_marks BIGINT,max_residual_bp DOUBLE,first_exception DATE
);
"""

# Evaluate consecutive returns in bounded batches. Join to the calendar rather
# than bridging a price gap. An overlap includes duplicate events of either type.
_BATCH = """
CREATE OR REPLACE TEMP TABLE sa_intervals AS
WITH grid AS (
    SELECT code,session FROM stock_scope CROSS JOIN sa_calendar WHERE code BETWEEN ? AND ?
), marks AS (
    SELECT code,session,close_price::DOUBLE AS c,adjusted_close::DOUBLE AS a,valid,
           count(*) OVER (PARTITION BY code,session) AS copies
    FROM stock_bars JOIN stock_scope USING(code) WHERE code BETWEEN ? AND ?
), ordered AS (
    SELECT code,session,g.session IS NOT NULL AS scheduled,c,a,
           (copies=1 AND valid AND c>0 AND a>0 AND isfinite(c) AND isfinite(a)) IS TRUE AS ok,
           lag(c) OVER w AS p,lag(a) OVER w AS b,lag(ok) OVER w AS prev_ok
    FROM grid g FULL JOIN marks USING(code,session)
    WINDOW w AS (PARTITION BY code ORDER BY session)
), terms AS (
    SELECT code,session,coalesce(dividends,0) dividends,coalesce(splits,0) splits,
           coalesce(missing_terms,0) missing_terms,coalesce(overlap,false) AS overlap,
           coalesce(cash,0) AS payout,p/coalesce(ratio,1) AS basis,c,a,b,
           (scheduled AND ok AND
             (prev_ok OR (session=(SELECT min(session) FROM sa_calendar)
                           AND e.session IS NULL))) IS NOT TRUE AS missing_mark
    FROM ordered FULL JOIN (SELECT * FROM sa_events WHERE code BETWEEN ? AND ?) e USING(code,session)
)
SELECT *,CASE WHEN NOT missing_mark AND NOT overlap AND missing_terms=0 AND b IS NOT NULL
              THEN CASE WHEN basis<=payout THEN 'Infinity'::DOUBLE ELSE
                   10000*least(abs(a/b-(c+payout)/basis),abs(a/b-c/(basis-payout))) END
         END AS residual_bp
FROM terms
"""

_FINAL = """
CREATE OR REPLACE TEMP TABLE stock_action_review AS
WITH flags AS (
    SELECT *,list_filter([
        IF(receipt_errors>0,'receipt_errors',NULL),
        IF(missing_terms>0,'missing_terms',NULL),
        IF("overlaps">0,'overlaps',NULL),
        IF(missing_marks>0,'missing_marks',NULL),
        IF(unexplained>0,'unexplained',NULL)], reason -> reason IS NOT NULL) AS blockers
    FROM sa_totals JOIN sa_intake USING(code)
)
SELECT * EXCLUDE(blockers),
       CASE WHEN len(blockers)>0 THEN 'UNRESOLVED'
            WHEN dividends+splits>0 THEN 'REVIEW_TERMS' ELSE 'NO_ACTIONS' END action_state,
       CASE WHEN len(blockers)=0 AND dividends+splits>0 THEN ['issuer_review']
            ELSE blockers END action_reasons,
       false AS research_authorized
FROM flags;
DROP TABLE sa_totals;
DROP TABLE sa_calendar;
DROP TABLE sa_events;
DROP TABLE sa_intake;
"""


def classify(db, *, batch_size=512):
    """Keep summary and dated exceptions on db. The caller owns the connection."""
    require(type(batch_size) is int and 1<=batch_size<=512,"Invalid action batch size")
    require(not db.execute("""SELECT 1 FROM stock_bars GROUP BY code,session
            HAVING count(*)>1 LIMIT 1""").fetchone(),"Duplicate stock close")
    codes=[row[0] for row in db.execute("SELECT code FROM stock_scope ORDER BY code").fetchall()]
    require(all(codes) and len(set(codes))==len(codes),"Ambiguous stock action scope")
    db.execute("CREATE OR REPLACE TEMP TABLE sa_calendar AS SELECT unnest(?)::DATE AS session",
               [stock_long_actions.sessions()])
    db.execute(_PREPARE)
    for offset in range(0,len(codes),batch_size):
        chunk=codes[offset:offset+batch_size]
        db.execute(_BATCH,[chunk[0],chunk[-1]]*3)
        db.execute("""
            INSERT INTO stock_action_exceptions
            SELECT code,session,missing_terms,overlap,missing_mark,
                   IF(isfinite(residual_bp),residual_bp,NULL),
                   residual_bp IS NOT NULL AND NOT isfinite(residual_bp)
            FROM sa_intervals
            WHERE missing_terms>0 OR overlap OR missing_mark OR residual_bp>1;
            INSERT INTO sa_totals
            SELECT code,sum(dividends),sum(splits),sum(missing_terms),count(*) FILTER(overlap),
                   count(*) FILTER(residual_bp>1),count(*) FILTER(missing_mark),
                   max(residual_bp) FILTER(isfinite(residual_bp)),
                   min(session) FILTER(missing_terms>0 OR overlap OR missing_mark OR residual_bp>1)
            FROM sa_intervals GROUP BY code;
            DROP TABLE sa_intervals;
        """)
    db.execute(_FINAL)
    require(db.execute("SELECT count(*) FROM stock_action_review").fetchone()[0]==len(codes),
            "Incomplete action inventory")
