"""Rebuild the six frozen Lab runs from levels and a bisection fee ledger."""
from datetime import date

import numpy as np

from quantlab import archive_matrix, etf_lab, explore_studio, etf_attribution
from scripts.verify_etf_trials import ledger


def verify(key):
    folder = explore_studio.DEFAULT_ROOT/"archive-matrices"
    names = archive_matrix._get(folder,key)["symbols"]
    p,r = archive_matrix._load(folder,key,names)
    spec = dict(p["window"],ranking="momentum",allocation="equal",top_n=20,lookback=252,
                frequency="monthly",delay=1,fee_bp=5,benchmark="SPY",min_dollar_volume=0,
                cash_pct=0,cap_pct=100,positive=False,max_volatility=0,max_drawdown=0,sma=0)
    days = p["days"]
    first = next(i for i,d in enumerate(days) if int(d[:4])==spec["start_year"])
    plan = dict(matrix=key,name="Independent check",symbols=names,start=days[first],end=days[-1],
                settings=spec,builder=dict(entry="both",period=200,exit_drawdown=20,volatility_target=15))
    for width in (63,126,252):
        for frequency in ("monthly","quarterly"):
            spec.update(lookback=width,frequency=frequency)
            result = etf_lab._run(folder,plan,p["creator"],frozen=True)[0]["result"]
            report = etf_attribution.attribute(plan,p,r,result)
            orders = {}
            for i in range(first,len(days)):
                if days[i][:7] == days[i-1][:7]:
                    continue
                if frequency=="quarterly" and days[i][5:7] not in ("01","04","07","10"):
                    continue
                past = r[i-253:i-1]
                levels = np.cumprod(1+past,axis=0)
                ranked = np.argsort(-(levels[-1]/levels[-1-width] if width<252 else levels[-1]),kind="stable")[:20]
                keep = [j for j in ranked if levels[-1,j]>levels[-201,j]
                        and levels[-1,j]>levels[-200:,j].mean()
                        and levels[-1,j]>.8*levels[-64:,j].max()]
                vol = np.std(past[-63:,keep].sum(axis=1)/20,ddof=1)*np.sqrt(252)
                orders[i] = dict.fromkeys(keep, .05*min(1.,.15/vol) if vol else .05)
            path,cost = ledger(r,first,orders)
            np.testing.assert_allclose(path,result["wealth"]["strategy"],atol=1e-7,rtol=0)
            years = (date.fromisoformat(days[-1])-date.fromisoformat(days[first])).days/365.25
            account = result["accounts"]["strategy"]
            np.testing.assert_allclose([cost,path[-1]-10000,(path[-1]/10000)**(1/years)-1,
                                        max(1-path/np.maximum.accumulate(np.r_[10000.,path])[1:])],
                                       [report["fees"],report["net"],account["cagr"],account["max_drawdown"]],
                                       atol=1e-7,rtol=0)
            print(len(names),width,frequency,len(path),round(path[-1],2))


if __name__ == "__main__":
    for sample in (etf_lab.TEN_YEAR,etf_lab.FROZEN):
        verify(sample)
