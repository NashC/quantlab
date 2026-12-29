"""Screen US ETF histories against other EODHD US listings, without joining prices."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory

from quantlab import archive_catalog, quality_snapshot as snap, rotation_dates, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.universe_returns import export

CHECKPOINT = "341320a12736625a9f35bdc654fd4f09ed6fce165a4cd9a8627e3831a4fed93b"


def candidates(db,days):
    db.execute("""CREATE TEMP TABLE cal AS SELECT session,row_number() OVER (ORDER BY session) AS i
               FROM (SELECT unnest(?::DATE[]) AS session)""",[days])
    db.execute("""CREATE TEMP TABLE directory AS
        SELECT l.code,l.isin,l.asset_class,l.currency,l.name,r.id,r.sha256,
               regexp_replace(l.code,'_old[0-9]*$','') AS stem,
               coalesce(l.asset_class='ETF' AND l.currency='USD',false) AS in_scope
        FROM listings l LEFT JOIN receipts r ON l.code=r.code AND l.market=r.market AND r.kind='eod'
        WHERE l.market='US' AND l.addressable""")
    db.execute("CREATE UNIQUE INDEX tickers ON directory(code)")
    db.execute("""CREATE TEMP VIEW bars AS
        SELECT id,i,session,open_price AS op,high,low,close_price AS p,volume AS v
        FROM prices JOIN cal USING(session)
        WHERE volume>0 AND low>0 AND low<=open_price AND low<=close_price
          AND high>=open_price AND high>=close_price""")
    # Hash only to generate leads. Recheck price agreement without hashes on all dates.
    db.execute("""CREATE TEMP TABLE seeds AS
        SELECT id,hash(i,op,high,low,p) AS signature
        FROM bars JOIN directory USING(id)
        WHERE in_scope AND i%5=0 AND high>low""")
    db.execute("""CREATE TEMP TABLE matches AS
        SELECT s.id AS lhs,b.id AS rhs,count(*) AS hits
        FROM bars b JOIN seeds s ON s.signature=hash(b.i,b.op,b.high,b.low,b.p)
        JOIN directory d ON d.id=b.id
        WHERE b.i%5=0 AND b.high>b.low AND b.id<>s.id AND d.currency='USD'
        GROUP BY s.id,b.id HAVING count(*)>=3""")
    db.execute("DROP TABLE seeds")
    db.execute("""CREATE TEMP TABLE links AS
        WITH pairs AS (
            SELECT a.code,b.code AS peer FROM directory a JOIN directory b USING(stem)
            WHERE a.in_scope AND a.code<>b.code
            UNION SELECT a.code,b.code FROM directory a JOIN directory b USING(isin)
            WHERE a.in_scope AND a.code<>b.code AND a.isin<>''
            UNION SELECT a.code,b.code FROM matches m JOIN directory a ON m.lhs=a.id
            JOIN directory b ON m.rhs=b.id)
        SELECT a.code,b.code AS peer,a.id AS lhs,b.id AS rhs,a.stem=b.stem AS same_stem,
               coalesce(a.isin=b.isin AND a.isin<>'',false) AS same_isin,
               coalesce(m.hits,0) AS hits
        FROM pairs x JOIN directory a ON a.code=x.code JOIN directory b ON b.code=x.peer
        LEFT JOIN matches m ON m.lhs=a.id AND m.rhs=b.id""")


def compare(db):
    # Bounded annual joins fit the read-only archive's memory limit.
    db.execute("""CREATE TEMP TABLE overlap AS
        SELECT code,peer,0::BIGINT AS i,0::DOUBLE AS p,false AS close_match,
               false AS full_match,false AS volume_match FROM links WHERE false""")
    for year, in db.execute("SELECT DISTINCT year(session) FROM cal ORDER BY 1").fetchall():
        db.execute("""INSERT INTO overlap
          WITH relevant AS MATERIALIZED (
            SELECT * FROM bars WHERE session BETWEEN ?::DATE AND ?::DATE
            AND id IN (SELECT lhs FROM links UNION SELECT rhs FROM links))
          SELECT code,peer,a.i,a.p,abs(a.p-b.p)<=0.005,
              a.p=b.p AND a.op=b.op AND a.high=b.high AND a.low=b.low,a.v=b.v
          FROM links JOIN relevant a ON a.id=lhs JOIN relevant b ON b.id=rhs AND b.i=a.i""",
          [f"{year}-01-01",f"{year}-12-31"])
    db.execute("""CREATE TEMP TABLE spans AS
        WITH marked AS (
            SELECT *,sum((NOT close_match)::INT) OVER (
              PARTITION BY code,peer ORDER BY i ROWS UNBOUNDED PRECEDING) AS grp
            FROM overlap)
        SELECT code,peer,min(session) AS first_match,max(session) AS last_match,
               count(*) AS common_matches,count(DISTINCT p) AS distinct_closes,
               countif(full_match) AS exact_ohlc,countif(volume_match) AS same_volume,
               max(i)-min(i)+1 AS elapsed_sessions
        FROM marked JOIN cal USING(i) WHERE close_match GROUP BY code,peer,grp
        HAVING count(*)>=10 AND count(DISTINCT p)>=5""")
    db.execute("""CREATE TEMP TABLE findings AS
        WITH counts AS (
          SELECT code,peer,count(*) AS common,countif(close_match) AS close_matches,
                 countif(full_match) AS full_matches FROM overlap GROUP BY code,peer),
        longest AS (
          SELECT * FROM spans QUALIFY row_number() OVER
            (PARTITION BY code,peer ORDER BY common_matches DESC,first_match)=1)
        SELECT l.code,l.peer,a.isin,b.isin AS peer_isin,b.name AS peer_name,
          b.asset_class AS peer_asset,l.same_stem,l.same_isin,l.hits AS sample_hits,
          coalesce(c.common,0) AS common,coalesce(c.close_matches,0) AS close_matches,
          coalesce(c.full_matches,0) AS full_matches,s.first_match,s.last_match,
          s.common_matches,s.exact_ohlc,s.same_volume,s.elapsed_sessions,
          CASE WHEN l.rhs IS NULL THEN 'missing_receipt'
               WHEN s.common_matches IS NULL THEN 'no_sustained_match'
               WHEN l.same_isin THEN 'shared_identifier'
               WHEN s.exact_ohlc>=10 AND s.same_volume>=10 THEN 'price_and_volume'
               WHEN s.exact_ohlc>=10 THEN 'price_only'
               ELSE 'close_only' END AS evidence,
          a.sha256 AS receipt,b.sha256 AS peer_receipt
        FROM links l JOIN directory a ON l.code=a.code JOIN directory b ON l.peer=b.code
        LEFT JOIN counts c ON c.code=l.code AND c.peer=l.peer
        LEFT JOIN longest s ON s.code=l.code AND s.peer=l.peer""")


def run(root):
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    with archive_catalog.verified_snapshot(world_trade_dates.DEFAULT_DATABASE,
            world_trade_dates.DEFAULT_QUALITY) as (db,(cp,_)):
        require(digest(json_bytes(cp))==CHECKPOINT,"Archive changed")
        candidates(db,days)
        scope,other = db.execute("SELECT countif(in_scope),count(id) FROM directory").fetchone()
        require(scope==9044,"Different USD scope")
        print("Candidate links",db.execute("SELECT count(*) FROM links").fetchone(),flush=True)
        compare(db)
        export(db,"SELECT * FROM findings ORDER BY code,peer",root/"links.csv")
        export(db,"SELECT * FROM spans ORDER BY code,peer,first_match",root/"spans.csv")
        stats = {k:dict(links=n,codes=c) for k,n,c in db.execute(
            "SELECT evidence,count(*),count(distinct code) FROM findings GROUP BY evidence").fetchall()}
    summary = dict(checkpoint=CHECKPOINT,scope=scope,us_receipts=other,evidence=stats,certified=False,
                   files={f.name:snap.sha(f) for f in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(summary))
    print(summary)


if __name__=="__main__":
    os.umask(0o077)
    out = Path(sys.argv[1])
    parent = snap.destination(out.parent)
    require(not out.exists() and not out.is_symlink(),"Choose a fresh path")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"matches"
        stage.mkdir()
        run(stage)
        stage.rename(parent/out.name)
