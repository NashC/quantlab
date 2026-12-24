"""Rebuild the six frozen Lab runs from levels and a bisection fee ledger."""
from datetime import date

import numpy as np

from quantlab import archive_matrix, etf_lab, explore_studio, etf_attribution
from scripts.verify_etf_trials import ledger


def verify(key, screened=False):
    folder = explore_studio.DEFAULT_ROOT/"archive-matrices"
    names = archive_matrix._get(folder,key)["symbols"]
    p,r,volume = archive_matrix._load(folder,key,names,with_volume=True)
    spec = dict(p["window"],ranking="momentum",allocation="equal",top_n=20,lookback=252,
                frequency="monthly",delay=1,fee_bp=5,benchmark="SPY",min_dollar_volume=0,
                cash_pct=0,cap_pct=100,positive=False,max_volatility=0,max_drawdown=0,sma=0)
    if screened:
        spec.update(min_dollar_volume=1000000,max_volatility=60,cash_pct=10)
    days = p["days"]
    first = next(i for i,d in enumerate(days) if int(d[:4])==spec["start_year"])
    plan = dict(matrix=key,name="Independent check",symbols=names,start=days[first],end=days[-1],
                settings=spec,builder=dict(entry="both",period=200,exit_drawdown=20,volatility_target=15))
    spy,spy_fee = ledger(r,first,{first:{names.index("SPY"):1.}})
    cases, rates, losses, wins = [], [], [], 0
    for width in (63,126,252):
        for frequency in ("monthly","quarterly"):
            spec.update(lookback=width,frequency=frequency)
            result = etf_lab._run(folder,plan,p["creator"],frozen=True)[0]["result"]
            report = etf_attribution.attribute(plan,p,r,result)
            orders, reset = {}, {}
            for i in range(first,len(days)):
                if days[i][:7] == days[i-1][:7]:
                    continue
                if frequency=="quarterly" and days[i][5:7] not in ("01","04","07","10"):
                    continue
                past = r[i-253:i-1]
                levels = np.cumprod(1+past,axis=0)
                liquid = np.flatnonzero(volume[i-64:i-1].mean(axis=0)>=spec["min_dollar_volume"])
                reset[i] = dict.fromkeys(liquid,1/len(liquid)) if len(liquid) else {}
                pool = liquid
                if screened:
                    pool = liquid[past[-width:,liquid].std(axis=0,ddof=1)*np.sqrt(252)<=.60]
                score = levels[-1]/levels[-1-width] if width<252 else levels[-1]
                ranked = pool[np.argsort(-score[pool],kind="stable")[:20]]
                keep = [j for j in ranked if levels[-1,j]>levels[-201,j]
                        and levels[-1,j]>levels[-200:,j].mean()
                        and levels[-1,j]>.8*levels[-64:,j].max()]
                weight = (1-spec["cash_pct"]/100)/len(ranked) if len(ranked) else 0.
                vol = np.std(past[-63:,keep].sum(axis=1)*weight,ddof=1)*np.sqrt(252)
                orders[i] = dict.fromkeys(keep, weight*min(1.,.15/vol) if vol else weight)
            path,cost = ledger(r,first,orders)
            base,_ = ledger(r,first,reset)
            np.testing.assert_allclose(base,result["wealth"]["reset"],atol=1e-7,rtol=0)
            gap = report["relative"]
            np.testing.assert_allclose([path[-1]-spy[-1],cost-spy_fee],
                [sum(f["net"] for f in gap["funds"]),gap["fee_gap"]],atol=1e-7,rtol=0)
            np.testing.assert_allclose(path,result["wealth"]["strategy"],atol=1e-7,rtol=0)
            years = (date.fromisoformat(days[-1])-date.fromisoformat(days[first])).days/365.25
            account = result["accounts"]["strategy"]
            np.testing.assert_allclose([cost,path[-1]-10000,(path[-1]/10000)**(1/years)-1,
                                        max(1-path/np.maximum.accumulate(np.r_[10000.,path])[1:])],
                                       [report["fees"],report["net"],account["cagr"],account["max_drawdown"]],
                                       atol=1e-7,rtol=0)
            cases.append(dict(lookback=width,frequency=frequency,account=account,baseline=result["accounts"]["reset"]))
            wins += int(path[-1]>base[-1])
            rates.append((path[-1]/10000)**(1/years)-1)
            losses.append(max(1-path/np.maximum.accumulate(np.r_[10000.,path])[1:]))
    from quantlab.etf_grid import summarize
    grid = summarize(cases)
    np.testing.assert_allclose([grid["wins"],grid["median_cagr"],grid["worst_drawdown"]],
                               [wins,np.median(rates),max(losses)],rtol=0,atol=1e-10)
    print(len(names),screened,grid)


if __name__ == "__main__":
    for sample in (etf_lab.TEN_YEAR,etf_lab.FROZEN):
        verify(sample)
        verify(sample,True)
