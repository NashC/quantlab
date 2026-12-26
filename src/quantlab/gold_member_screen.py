"""Dated US stock screens including delisted listings, without performance selection."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from quantlab.gold_lab import dispatch


def plans():
    for start,end in ((2011,2015),(2016,2020),(2011,2020)):
        for filters in ({},dict(min_adv=10000000,max_vol_pct=30)):
            for rule in ("momentum_63","momentum_126","momentum_252","volatility_63"):
                yield dict(market="US",currency="USD",asset="Common Stock",
                           symbols="",members=True,estimate=False,unique=False,
                           start=start,end=end,frequency="quarterly",count=10,
                           rule=rule,control="equal",bp=5,**filters)


def screen(studio):
    snapshot=dispatch(studio,{"action":"gold_catalog"})["snapshot"]
    rows=[]
    for plan in plans():
        args=dict(plan=plan,snapshot=snapshot)
        dates=dispatch(studio,dict(action="gold_coverage",**args))["dates"]
        sizes=[n for _,n,_ in dates]
        legs=dispatch(studio,dict(action="gold_replay",**args))["legs"]
        rows.append(dict(plan=plan,minimum=min(sizes),maximum=max(sizes),
                         details=[leg.get("blocker") for leg in legs],
                         blockers=[leg.get("reason") for leg in legs],
                         events=[leg["events"] for leg in legs]))
    return dict(snapshot=snapshot,rows=rows)


if __name__=="__main__":
    package,review,calendar,out=map(Path,sys.argv[1:])
    data=screen(SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar))
    out.write_text(json.dumps(data,sort_keys=True,allow_nan=False))
