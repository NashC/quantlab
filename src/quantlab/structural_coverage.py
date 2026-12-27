"""Classify structural limits without shrinking portfolios or changing the universe."""
from collections import Counter
from pathlib import Path
import json
import sys

import duckdb

from quantlab.gold_lab import checked,schedule
from quantlab.gold_silver import PARENT
from quantlab.market_intervals import COVERAGE
from quantlab.world_blockers import GRID,PROTECTED
from quantlab.historian import require


def run(root,wide,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    checked(wide/"coverage77.json",COVERAGE)
    checked(wide/"world74.json",GRID)
    rows=json.loads((wide/"world74.json").read_bytes())["rows"]
    report=json.loads((wide/"coverage77.json").read_bytes())
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("g")
        evidence=db.sql("""with lines as (select *,
            count(distinct id) over(partition by market,currency,isin,date_trunc('month',fill)) n,
            count(distinct isin) over(partition by market,id,date_trunc('month',fill)) identities
            from g where market not in ('US','TO'))
            select market,asset_class,currency,k,
            countif(isin_lines=1 and cash_flag=''),
            countif(n=1 and identities=1 and length(trim(isin))=12 and cash_flag=''),
            count(distinct isin),count(*) from lines group by all""").fetchall()
    sizes={(m,a,c,i):v for m,a,c,i,*v in evidence}
    results=[]
    for m,section in report["markets"].items():
        for item in section["records"]:
            idx=item["index"]
            p=rows[idx]["plan"]
            require(p["market"]==m and [not leg for leg in item["legs"]]==rows[idx]["trial"],
                    "Incorrect structural comparison")
            reasons={x[0] for leg in item["legs"] for x in leg}
            if not reasons&PROTECTED:
                continue
            fills,_=schedule(meta["markets"][m]["days"],p)
            minimum=[min(col) for col in zip(*(sizes.get((m,p["asset"],p["currency"],i),
                                                        [0,0,0,0]) for i in fills))]
            need=p["count"]
            require((minimum[0]<need)==("underfilled" in reasons),"Selection size mismatch")
            if minimum[0]>=need:
                route="execution or exit"
            elif minimum[3]<need:
                route="insufficient observed listings"
            elif minimum[2]<need:
                route="too few distinct securities"
            elif minimum[1]<need:
                route="identity or cash review"
            elif item["local_complete"]:
                route="local simulation complete"
            else:
                route="local size met but replay blocked"
            results.append(dict(index=idx,market=m,route=route,minimum=minimum))
    require(len(results)==len({x["index"] for x in results})==2285,"Unexpected structural scope")
    summary=Counter(r["route"] for r in results)
    print(summary)
    with out.open("x") as stream:
        json.dump(dict(source=COVERAGE,summary=summary,rows=results,promotions=0),stream,sort_keys=True)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
