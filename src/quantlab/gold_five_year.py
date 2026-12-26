"""Screen fixed ETF baskets without ranking outcomes or changing the broad scan."""
from pathlib import Path
from types import SimpleNamespace
import json
import sys

from quantlab.gold_lab import BasketUnavailable, dispatch

BASKETS = (
    ("US","USD","SPY AGG BIL GLD EFA"),
    ("US","USD","XLB XLE XLF XLI XLK XLP XLU XLV XLY"),
    ("US","USD","BIL SHY IEI IEF TLT"),
    ("US","USD","SPY QQQ GLD TLT"),
    ("TO","CAD","XIU XBB XSB XSP XIN"),
)


def screen(studio,baskets=BASKETS):
    snapshot=dispatch(studio,{"action":"gold_catalog"})["snapshot"]
    rows=[]
    for market,currency,symbols in baskets:
        for start in (2011,2016):
            for frequency in ("monthly","quarterly"):
                for rule in ("momentum_63","volatility_63","inverse_volatility"):
                    p=dict(market=market,asset="ETF",currency=currency,start=start,end=start+4,
                           symbols=symbols,frequency=frequency,rule=rule,control="equal",
                           bp=5,count=3,members=False,unique=False,estimate=False)
                    item=dict(plan=p)
                    rows.append(item)
                    try:
                        result=dispatch(studio,dict(action="gold_replay",plan=p,snapshot=snapshot))
                    except BasketUnavailable as error:
                        item["reason"]=str(error)
                        continue
                    item["reason"]=" / ".join(x["reason"] for x in result["legs"] if "reason" in x)
                    if not item["reason"]:
                        counts=[x["eligible"] for x in result["legs"][1]["orders"].values()]
                        item.update(minimum=min(counts),maximum=max(counts))
    return dict(snapshot=snapshot,rows=rows)


if __name__=="__main__":
    package,review,calendar,out=map(Path,sys.argv[1:])
    data=screen(SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar))
    out.write_text(json.dumps(data,sort_keys=True))
    print(len(data['rows']),sum(not x['reason'] for x in data['rows']))
