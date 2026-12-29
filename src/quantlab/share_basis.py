"""Forward split basis for ETF price, volume and cash. Retrospective research only."""
from quantlab import volume_basis
from pathlib import Path
import sys

import duckdb
import pandas as pd

from quantlab.canonical_backtest import INPUTS,attach,BOOK,ledger
from quantlab.discrepancy_causes import RETURNS
from quantlab.scale_replay import STUDY,LEDGER,scale_ledger
from quantlab.qualified_replay import checked,json_bytes,publish,require,snap
from quantlab.universe_returns import export

SOURCE="7d07cb5c906bbcf7513b18e6e3190e8c447012f224abf477b703e03c8d9f0156"
CASH="799544fad34f09472573605ada9f660fd92c0e5e1af9d8b47d80b1bff48e14be"


def verify_tvix(base):
    feeds,_=scale_ledger.source(base,{"TVIX","TVIXF"})
    left,right=(feeds[k]["eod"] for k in ("TVIX","TVIXF"))
    days=[d for d in left if "2018-06-08"<=d<"2019-12-02"]
    require(len(days)==373,"Different price interval")
    for day in days:
        a,b=left[day],right[day]
        require(a["volume"]==b["volume"] and abs(a["close"]*100-b["close"])<1e-7 and
                all(abs(a[k]*100-b[k])<=.0055 for k in ("open","high","low")),"Different peer marks")


NORMALIZE="""
-- marks.vol is now as-traded. factor is only the forward presentation basis.
WITH changes AS (
    SELECT *,sum(reset_basis::INTEGER) OVER w AS segment
    FROM marks WINDOW w AS (PARTITION BY id ORDER BY ordinal ROWS UNBOUNDED PRECEDING)
), cumulative AS (
    SELECT *, product(units) OVER w AS factor
    FROM changes WINDOW w AS (PARTITION BY id,segment ORDER BY ordinal ROWS UNBOUNDED PRECEDING)
), bars AS (
    SELECT *,op*scale*factor AS opening,hi*scale*factor AS high_price,
        lo*scale*factor AS low_price,cl*scale*factor AS closing,vol/factor AS shares,
        cash*factor AS distribution,cl*scale*vol AS dollar_volume
    FROM cumulative
), previous AS (
    SELECT *,lag(closing) OVER w AS previous_close
    FROM bars WINDOW w AS (PARTITION BY id,segment ORDER BY ordinal)
)
SELECT *,CASE WHEN economic IS NOT NULL AND previous_close>0 AND
    (action<>1 OR distribution IS NOT NULL) THEN (closing+coalesce(distribution,0))/previous_close-1
    END AS normalized_return FROM previous
"""


def run(base,root):
    checked(base/"canonical-v3",RETURNS)
    checked(base/"ohlcv-source-v1",SOURCE)
    checked(base/"dividend-v1",CASH)
    verify_tvix(base)
    entries=scale_ledger.read(base/"scale-ledger-v1",LEDGER)
    book=ledger.read(base/"versioned",BOOK,1,STUDY)
    factors=[(r["code"],r["session"],1/r["divisor"],"proposed") for r in entries if r["code"]!="TVIX"]
    factors.extend((r["code"],r["session"],float(r["new_factor"]),"documented") for r in book)
    with duckdb.connect(config={"memory_limit":"2GB","threads":2,"temp_directory":str(root.parent/"spill")}) as db:
        attach(db,base)
        db.register("overrides",pd.DataFrame(factors,columns=["code","day","ratio","evidence"]))
        for name,path in (("bars","ohlcv-source-v1/raw"),("cash_events","dividend-v1/events"),
                          ("actions","canonical-v3/actions")):
            db.read_parquet(str(base/(path+".parquet"))).create_view(name)
        db.execute("""CREATE TEMP TABLE event_info AS SELECT a.id,a.ex_date,a.amount,a.events,a.kind,
            a.wrong_unit,d.finding,d.research_return FROM actions a SEMI JOIN universe u USING(id)
            LEFT JOIN cash_events d ON d.id=a.id AND d.ex_date=a.ex_date""")
        volume_basis.register(db)
        db.execute("""CREATE TEMP VIEW marks AS SELECT p.id,p.code,p.ordinal,p.session,b.op,b.hi,b.lo,b.cl,b.vol/divisor AS vol,b.vol AS provider_volume,
            p.economic,p.valid,p.status,p.action,p.recovered,
            CASE WHEN p.code='TVIX' AND p.session>='2018-06-08' AND p.session<'2019-12-02'
                 THEN 100 ELSE 1 END AS scale,
            CASE WHEN p.action=1 AND a.events=1 AND NOT a.wrong_unit AND p.cash>0 THEN p.cash END AS cash,
            CASE WHEN p.action=1 THEN a.finding END AS convention,a.research_return,
            coalesce(o.ratio,CASE WHEN p.action=2 AND a.events=1 AND a.amount>0 THEN a.amount END,1.) AS units,
            o.evidence, (p.status IN (3,5) OR p.action=3 OR
                (p.action=2 AND (a.amount IS NULL OR a.amount<=0)) OR
                (p.code='TVIX' AND p.session='2018-06-08')) AS reset_basis
            FROM prices p JOIN bars b USING(id,ordinal,session)
            LEFT JOIN split_intervals z ON z.id=p.id AND p.session>=z.since::date AND p.session<z.until_day::date
            LEFT JOIN event_info a ON a.id=p.id AND a.ex_date=p.session
            LEFT JOIN overrides o ON o.code=p.code AND o.day::DATE=p.session""")
        db.execute("CREATE TEMP TABLE normalized AS "+NORMALIZE)
        n,invalid,scaled,changed,divs,matched=db.execute("""SELECT count(*),
            countif(vol IS NULL OR NOT isfinite(vol) OR NOT isfinite(factor) OR factor<=0 OR
                abs(closing*shares-dollar_volume)>1e-10*greatest(1,abs(dollar_volume)) OR
                (valid AND (low_price>least(opening,closing) OR high_price<greatest(opening,closing))) OR
                (normalized_return IS NOT NULL AND evidence IS NULL AND
                 NOT (code='TVIX' AND session='2019-12-02') AND abs(normalized_return-economic)>1e-9) OR
                (research_return IS NOT NULL AND abs(normalized_return-research_return)>1e-9)),
            countif(scale<>1),countif(evidence IS NOT NULL),count(research_return),
            countif(status=10 AND convention='discount_only' AND research_return IS NOT NULL)
            FROM normalized""").fetchone()
        print(n,invalid,scaled,changed,divs,matched,flush=True)
        require((n,invalid,scaled,changed,divs,matched)==(11843061,0,373,6,187384,22847),"Panel drift")
        for r in entries:
            v=db.execute("SELECT normalized_return FROM normalized WHERE code=? AND session=?",
                         [r["code"],r["session"]]).fetchone()[0]
            require(abs(v-r["proposed_return"])<1e-10,"Incorrect event growth")
        export(db,"""SELECT id,code,ordinal,session,segment,factor,scale,units,evidence,valid,recovered,status,
            opening,high_price,low_price,closing,shares,dollar_volume,distribution,convention,
            normalized_return,research_return IS NOT NULL AS cash_reconciled
            FROM normalized ORDER BY id,ordinal""",root/"bars.parquet")
        report=dict(inputs=INPUTS,raw=SOURCE,ledger=LEDGER,book=BOOK,cash=CASH,rows=n,
            tvix=scaled,events=changed,reconciled=divs,discount_only=matched,certified=False,
            files={"bars.parquet":snap.sha(root/"bars.parquet")})
        (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,root))
