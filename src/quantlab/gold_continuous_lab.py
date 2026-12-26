"""Assemble a private offline strategy builder. Keep daily observations separate from signals."""
from pathlib import Path
from math import isfinite
from tempfile import NamedTemporaryFile
import json
import sys

import duckdb

from quantlab.gold_quarter_lab import BATCH, PARENT, checked, dated, require, scenarios, schedule

BENCHMARKS={"SPY":"US78462F1030","QQQ":"US46090E1038","IWM":"US4642876555",
            "VTI":"US9229087690","BIL":"US78468R6633"}


def assemble(package,folder,*,etf=False):
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_bytes())
    scope=meta["markets"]["US"]
    days=scope["days"]
    checked(package/"gold.parquet",meta["signals"])
    checked(package/"US.parquet",scope["sha256"])
    fills,end=schedule(days,dict(start=2011,end=2020,frequency="quarterly"))
    selected=None if etf else dated(package,days,fills)
    marks={} if etf else scenarios(folder,days)
    quarters=[]
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("g")
        db.read_parquet(str(package/"US.parquet")).create_view("t")
        if etf:
            from quantlab.gold_etf_screen import screen, fingerprint
            selected,stats=screen(db,days)
        funds={}
        for symbol,isin in BENCHMARKS.items():
            rows=db.execute("""select distinct id,isin from g where market='US' and currency='USD'
                and code=? and asset_class='ETF'""",[symbol]).fetchall()
            require(len(rows)==1 and rows[0][1]==isin)
            funds[symbol]=rows[0][0]
        for k,stop in zip(fills,fills[1:]+[end+1],strict=True):
            picks={rule:[[x["id"],x["code"]] for x in names]
                   for rule,names in selected[k].items() if rule!="equal"}
            keys=sorted({key for names in picks.values() for key,_ in names}|set(funds.values()))
            # Include the next rebalance price for outgoing holdings, never for ranking.
            last=min(stop,end)
            tape={key:[None]*(last-k+1) for key in keys}
            for key,i,r,px in db.execute("""select id,i,ret,px from t where id in (select unnest(?))
                    and i between ? and ?""",[keys,k,last]).fetchall():
                require(px is not None and isfinite(px) and px>0)
                require(tape[key][i-k] is None and r is not None and isfinite(r) and r> -1)
                tape[key][i-k]=r
            cash=[[key,i-k,marks[key,i]] for key in keys for i in range(k+1,stop)
                  if (key,i) in marks and tape[key][i-k] is None]
            quarters.append(dict(days=days[k:stop],signal=days[k-1],picks=picks,tape=tape,cash=cash))
    data=dict(quarters=quarters,funds=funds,snapshot=PARENT,batch=BATCH,execution_authorized=False)
    if etf:
        data.update(universe="US ETFs",stats=stats,batch=fingerprint(data))
    return data


def html(package,folder):
    base=Path(__file__).parent
    if (folder/"third-wave.json").exists() and not (folder/"cash-progress-3.json").exists():
        raise ValueError("Rebuild dividend reports through --third before rendering the strategy builder.")
    data=assemble(package,folder)
    if (folder/"cash-progress-3.json").exists():
        from quantlab.gold_trade_checks import trade_checks
        data["tradeChecks"]=trade_checks(folder)
    if (folder/"trade-references-v2.json").exists():
        from quantlab.gold_trade_checks import reconcile
        data["tradeReview"]=reconcile(folder,data)
    from quantlab.gold_window_gaps import window_gaps
    data["windows"]=window_gaps(data)
    if (folder/"price-audit.json").exists():
        from quantlab.gold_price_review import price_review
        data["priceReview"]=price_review(folder,data)
        from quantlab.gold_mark_replay import replays
        data["qualified"]=replays(data)
    from quantlab.gold_action_queue import triage, isolated
    data["review"]=triage(folder,data["windows"])
    etf=assemble(package,folder,etf=True)
    etf["windows"]=window_gaps(etf)
    days=json.loads((package/"execution.json").read_bytes())["markets"]["US"]["days"]
    etf["review"]=isolated(folder,etf,days)
    if (folder/"etf-events.json").exists():
        from quantlab.gold_etf_replay import corrections
        etf["reviewedRuns"]=corrections(etf)
    etf_json=json.dumps(etf,separators=(",",":"),allow_nan=False).replace("<",r"\u003c")
    payload=json.dumps(data,separators=(",",":"),allow_nan=False).replace("<",r"\u003c")
    page=(base/"gold_builder.html").read_text().replace("/*DATA*/",payload).replace("/*ETF*/",etf_json)
    for name in ("etf_local_cost","gold_continuous","gold_costs","gold_drawdown","gold_saved","gold_evidence","gold_funnel"):
        page=page.replace("/*"+name+"*/",(base/(name+".js")).read_text())
    from quantlab.gold_quarter_dashboard import html as dashboard
    template=dashboard(folder)
    page=template.replace("<h1>Quarterly readiness</h1>",page+'<div id="stockQuarterly">'+"<h2>Quarterly readiness · independent tests</h2>")
    page=page.replace("</script></html>","</script></div></html>")
    page=page.replace("QuantLab · Quarterly readiness","QuantLab · Strategy builder")
    require("/*DATA*/" not in page and "id=\"builder\"" in page)
    return page


def build(package,folder):
    from quantlab.gold_quarter_dashboard import render
    page=html(package,folder)
    render(folder)
    with NamedTemporaryFile("w",dir=folder,delete=False) as f:
        f.write(page)
    Path(f.name).replace(folder/"Strategy Builder.html")


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
