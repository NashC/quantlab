"""Build a segmented, USD daily economic return series from sealed EODHD observations."""
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import duckdb

from quantlab import quality_snapshot as snap, rotation_dates
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.universe_returns import export

PARENT = "d82e574d3852881fc5f18a5a5205cca1c71353613f013841c4b748f61f192dd2"

# A segment starts at the first eligible pair after a break. Its key is
# (code, segment_id). Calendar offsets refer to the series' fixed XNYS grid.
SERIES = """
WITH aligned AS (
  SELECT code, i, prior_session, session, reconstructed, adjusted, issue, event,
         value, current_state, prior_state, gap_bp, reconstructed IS NOT NULL AS eligible_pair
  FROM pairs LEFT JOIN calendar USING(session)
), numbered AS (
  SELECT *, coalesce(max(i+1) FILTER (WHERE NOT eligible_pair) OVER w, min(i) OVER w) AS origin
  FROM aligned WINDOW w AS (PARTITION BY code ORDER BY i ROWS UNBOUNDED PRECEDING)
)
SELECT * EXCLUDE(i,origin), CASE WHEN eligible_pair THEN origin END AS segment_id,
       CASE WHEN eligible_pair THEN i-origin+1 ELSE 0 END AS run_length
FROM numbered ORDER BY code,session
"""


def calendar(db,days):
    db.execute("""CREATE TEMP TABLE calendar AS
        SELECT session,row_number() OVER w - 1 AS i,lag(session) OVER w AS prior_session
        FROM (SELECT unnest(?::DATE[]) AS session) WINDOW w AS (ORDER BY session)""",[days])


def validate(db):
    # Validate complete rows after writing. No duplicate or missing session can
    # silently extend an uninterrupted run. The first row still needs a predecessor.
    counts = db.execute("""WITH check_rows AS (
        SELECT *, lag(session) OVER w AS preceding_session,
               lag(run_length,1,0) OVER w AS preceding_run,
               lag(current_state) OVER w AS preceding_state
        FROM daily WINDOW w AS (PARTITION BY code ORDER BY session)
    )
    SELECT count(*),count(reconstructed),countif(run_length=1),countif(run_length>=252),
           countif((code IS NOT NULL AND prior_session IS NOT NULL AND session>prior_session
             AND (preceding_session IS NULL OR
               (preceding_session=prior_session AND preceding_state=prior_state))
             AND eligible_pair=(reconstructed IS NOT NULL)
             AND eligible_pair=(prior_state='traded' AND current_state='traded'
                                AND event IN ('ordinary','cash','split'))
             AND (adjusted IS NULL OR (isfinite(adjusted) AND adjusted> -1))
             AND (CASE WHEN eligible_pair THEN
                    isfinite(reconstructed) AND reconstructed> -1 AND segment_id IS NOT NULL
                    AND run_length=preceding_run+1
                  ELSE segment_id IS NULL AND run_length=0 END)) IS NOT TRUE)
    FROM check_rows""").fetchone()
    require(counts[-1]==0,"Invalid or nonconsecutive pair")
    return dict(zip(("pairs","reconstructed","segments","windows_252"),counts[:-1]))


def inputs(source):
    require(snap.sha(source/"summary.json")==PARENT,"Untrusted parent")
    manifest = json.loads((source/"summary.json").read_bytes())
    files = manifest["files"]
    parts = [source/name for name in sorted(files) if name.endswith(".parquet")]
    require(parts and all(snap.sha(p)==files[p.name] for p in
            [*parts,source/"receipts.csv",source/"coverage.csv"]),"Changed data")
    return manifest,parts


def build(source,root):
    manifest,parts = inputs(source)
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    require((manifest["first"],manifest["last"])==(days[0],days[-1]),"Changed calendar")
    with duckdb.connect(":memory:",config={"threads":2,"memory_limit":"1500MB",
                                          "temp_directory":str(root.parent/"spill")}) as db:
        calendar(db,days)
        db.read_parquet([str(p) for p in parts]).create_view("pairs")
        export(db,SERIES,root/"series.parquet")
        db.read_parquet(str(root/"series.parquet")).create_view("daily")
        counts = validate(db)
        db.read_csv(str(source/"coverage.csv"),all_varchar=True).create_view("directory")
        db.execute("""CREATE TABLE stats AS SELECT code,count(*) AS pairs,count(reconstructed) AS rebuilt,
           countif(run_length=1) AS segments,max(run_length) AS longest,
           countif(issue='unexplained') AS unexplained, countif(issue='backward_within_bp') AS backward
           FROM daily GROUP BY code""")
        require(db.execute("""SELECT count(*)=count(DISTINCT code) AND
               count(*)=? AND bool_and(coalesce(d.pairs::BIGINT,0)=coalesce(s.pairs,0)
               AND coalesce(d.reconstructed::BIGINT,0)=coalesce(s.rebuilt,0))
               FROM (SELECT * FROM directory WHERE currency='USD') d FULL JOIN stats s USING(code)""",
               [manifest["usd_codes"]]).fetchone()[0],"Incomplete USD inventory")
        export(db,"""SELECT code,isin,currency,s.* EXCLUDE(code) FROM directory
            LEFT JOIN stats s USING(code) WHERE currency='USD' ORDER BY code""",root/"codes.csv")
        counts.update(zip(("codes_with_pairs","codes_rebuilt","codes_252"),db.execute(
            "SELECT count(*),countif(rebuilt>0),countif(longest>=252) FROM stats").fetchone()))
    require(all(counts[k]==manifest["counts"][k] for k in
                ("pairs","reconstructed","codes_with_pairs","codes_rebuilt")),"Changed counts")
    shutil.copyfile(source/"receipts.csv",root/"receipts.csv")
    inputs(source)
    require(snap.sha(root/"receipts.csv")==manifest["files"]["receipts.csv"],"Changed receipts")
    result = dict(schema=1,parent=PARENT,snapshot=manifest["snapshot"],first=days[0],last=days[-1],
                  usd_codes=manifest["usd_codes"],counts=counts,certified=False,
                  files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result,snap.sha(root/"summary.json"))


def verify(root,key):
    require(snap.sha(root/"summary.json")==key,"Wrong economic series manifest")
    report = json.loads((root/"summary.json").read_bytes())
    require(report["schema"]==1 and report["parent"]==PARENT and
            set(report["files"])=={"series.parquet","codes.csv","receipts.csv"} and
            all(snap.sha(root/f)==h for f,h in report["files"].items()),"Changed economic series")
    return report


if __name__=="__main__":
    os.umask(0o077)
    source,out = map(Path,sys.argv[1:])
    parent = snap.destination(out.parent)
    target = parent/out.name
    require(not target.exists() and not target.is_symlink(),"Choose a fresh destination")
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/"dataset"
        stage.mkdir()
        build(source.resolve(),stage)
        stage.rename(target)
