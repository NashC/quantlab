"""Retrospective US member and international screens. No performance-based inclusion."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from quantlab.gold_equity_screen import GROUPS
from quantlab.gold_lab import BasketUnavailable, dispatch

STOCKS=("AMZN NFLX ADBE EBAY", "MSFT AAPL INTC CSCO", "JPM WFC BAC C",
        "KO PEP WMT PG", "AMZN ADBE ORLY AZO", "BRK-B GOOG AMZN NFLX")


def screen(studio, *, stocks=STOCKS, etfs=GROUPS, count=2, fixed=False,
           rules=("momentum_63","volatility_63","inverse_volatility")):
    snapshot=dispatch(studio,{"action":"gold_catalog"})["snapshot"]
    rows=[]
    groups=[("US","USD",s,"Common Stock") for s in stocks]
    groups.extend((m,c,s,"ETF") for m,c,s in etfs)
    for market,currency,symbols,asset in groups:
        for start,end in ((2011,2015),(2016,2020),(2011,2020)):
            for rule in rules:
                plan=dict(market=market,asset=asset,currency=currency,start=start,end=end,
                          symbols=symbols,frequency="quarterly",rule=rule,control="equal",
                          bp=5,count=count,members=asset=="Common Stock",unique=False,estimate=False)
                row=dict(plan=plan)
                rows.append(row)
                try:
                    result=dispatch(studio,dict(action="gold_replay",plan=plan,snapshot=snapshot))
                except BasketUnavailable as error:
                    row["reason"]=str(error)
                    continue
                row["reason"]=" / ".join(dict.fromkeys(x["reason"] for x in result["legs"] if "reason" in x))
                if not row["reason"]:
                    sizes=[o["eligible"] for o in result["legs"][1]["orders"].values()]
                    if fixed and any(n!=len(symbols.split()) for n in sizes):
                        row["reason"]="Incomplete fixed basket"
                        continue
                    row.update(minimum=min(sizes),maximum=max(sizes))
    return dict(snapshot=snapshot,rows=rows)


if __name__=="__main__":
    package,review,calendar,out=map(Path,sys.argv[1:])
    data=screen(SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar))
    out.write_text(json.dumps(data,sort_keys=True))
