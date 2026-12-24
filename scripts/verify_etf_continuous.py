"""Independent discovery-window reconstruction with direct levels and bisection."""
from statistics import stdev, mean
from math import sqrt
import numpy as np

from quantlab import archive_matrix, etf_lab, etf_grid_account, etf_forward_grid
from quantlab import etf_exposures, etf_relative_risk, explore_studio
from scripts.verify_etf_trials import ledger


def verify():
    folder = explore_studio.DEFAULT_ROOT/"archive-matrices"
    key = etf_lab.TEN_YEAR
    names = archive_matrix._get(folder,key)["symbols"]
    packet,r,v = archive_matrix._load(folder,key,names,with_volume=True)
    stop = packet["days"].index("2020-12-31")
    r,v = r[:stop],v[:stop]
    days = packet["days"][:stop+1]
    packet = dict(packet,days=days)
    items = {i["code"]:i for i in packet["instruments"]}
    labels = [etf_exposures.classify(items[s]) for s in names]
    settings = dict(packet["window"],ranking="momentum",allocation="equal",top_n=20,
        lookback=252,frequency="monthly",delay=1,fee_bp=5,benchmark="SPY",
        min_dollar_volume=1000000,cash_pct=10,cap_pct=100,positive=False,
        max_volatility=60,max_drawdown=0,sma=0)
    plan = dict(symbols=names,start="2016-01-04",end=days[-1],settings=settings,
        builder=dict(entry="both",period=200,exit_drawdown=20,volatility_target=15,
                     limits=dict(asset_cap=40,flagged_cap=10,correlation=90)))
    spy = r[:,names.index("SPY")]
    folds = etf_forward_grid.analyze(plan,packet,r,v,spy)["folds"]
    actual = etf_grid_account.run(plan,packet,r,v,spy,folds)
    first = days.index("2018-01-02")
    orders = {}
    for fold in folds:
        width = fold["winner"]["lookback"]
        for i in range(days.index(fold["test_start"]),days.index(fold["test_end"])+1):
            if days[i][:7]==days[i-1][:7] or (fold["winner"]["frequency"]=="quarterly"
                                              and int(days[i][5:7])%3!=1):
                continue
            past = r[i-253:i-1]
            levels = np.cumprod(1+past,axis=0)
            scores = np.prod(1+past[-width:],axis=0)
            liquid = v[i-64:i-1].mean(axis=0)>=1e6
            pool = np.flatnonzero(liquid & (past[-width:].std(axis=0,ddof=1)*sqrt(252)<=.6))
            top = sorted(pool,key=lambda j:-scores[j])[:20]
            weights = {}
            for j in top:
                price = levels[-1,j]
                if price<=max(levels[-201,j],levels[-200:,j].mean(),.8*levels[-64:,j].max()):
                    continue
                if np.ptp(past[-63:,j]) and all(np.corrcoef(past[-63:,j],past[-63:,k])[0,1]<=.9 for k in weights):
                    weights[j] = .9/len(top)
            groups = [[j for j in weights if labels[j]["flagged"]]]
            groups.extend([j for j in weights if labels[j]["asset"]==asset]
                          for asset in {labels[j]["asset"] for j in weights})
            for group,cap in zip(groups,[.1]+[.4]*(len(groups)-1)):
                total = sum(weights[j] for j in group)
                if total>cap:
                    for j in group:
                        weights[j] *= cap/total
            sigma = stdev([sum(row[j]*w for j,w in weights.items()) for row in past[-63:]])*sqrt(252)
            orders[i] = {j:w*min(1,.15/sigma) if sigma else w for j,w in weights.items()}
    path,cost = ledger(r,first,orders)
    base,_ = ledger(r,first,{first:{names.index("SPY"):1.}})
    np.testing.assert_allclose(path,actual["wealth"]["strategy"],rtol=0,atol=1e-7)
    row = next(a for a in etf_relative_risk.compare(actual,5) if a["model"]=="benchmark")
    active = [p/q-x/y for p,q,x,y in zip(path[1:],path,base[1:],base)]
    tracking = stdev(active)*sqrt(252)
    np.testing.assert_allclose([cost,tracking,mean(active)*252/tracking,path[-1]-base[-1]],
        [actual["accounts"]["strategy"]["cost"],row["tracking_error"],row["information_ratio"],
         row["net_gap"]],rtol=0,atol=1e-7)
    print(len(path),len(orders),path[-1],cost,tracking)


if __name__=="__main__":
    verify()
