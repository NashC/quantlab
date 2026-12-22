"""Independent P83 top-20 preset reference. No engine or production decoder imports."""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re

import numpy as np


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(folder, key, suffix=".json"):
    check(re.fullmatch("[0-9a-f]{64}",key), "Invalid digest")
    path = folder/(key+suffix)
    check(path.is_file() and not path.is_symlink(), "Missing original evidence")
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest()==key, "Changed evidence")
    return json.loads(raw) if suffix==".json" else raw


def verify(root, key):
    receipt = read(root/"archive-runs",key)
    plan, result = receipt["plan"], receipt["result"]
    spec = plan["settings"]
    check(spec==dict(start_year=spec["start_year"],end_year=spec["end_year"],frequency="monthly",
                     fee_bp=5,lookback=252,ranking="momentum",top_n=20,min_dollar_volume=0,
                     allocation="inverse_volatility",positive=False,cap_pct=10,cash_pct=0,
                     max_drawdown=0,max_volatility=0,sma=200,delay=1,benchmark="SPY"),
          "Expected unchanged top-20 preset")
    folder = root/"archive-matrices"
    info = read(folder,plan["matrix"])
    days, symbols = info["days"], plan["symbols"]
    check(info["schema"]==2 and symbols==sorted(set(symbols)), "Unexpected matrix format")
    raw = read(folder,info["blob"],".bin")
    by_name = {s:i for i,s in enumerate(info["symbols"])}
    columns = np.frombuffer(raw,dtype="<f8").reshape(len(by_name),2,len(days)-1)[:,0,:]
    returns = columns[[by_name[s] for s in symbols]].T
    spy = columns[by_name["SPY"]]
    first = next(i for i,d in enumerate(days) if int(d[:4])==spec["start_year"])
    check(days[first:]==result["days"] and first>=253 and result["detail_stride"]==1,
          "Incomplete calendar or receipt")
    n = len(symbols)
    labels = ["strategy","reset","hold","benchmark"]
    book = np.zeros((4,n+1))
    cash = np.full(4,10000.)
    fees, turnover = np.zeros(4), np.zeros(4)
    wealth, fills = [], 0
    for i in range(first,len(days)):
        book[:,:n] *= 1+returns[i-1]
        book[:,n] *= 1+spy[i-1]
        if days[i][:7]!=days[i-1][:7]:
            event = result["rebalances"][fills]
            check(event["fill"]==days[i] and event["decision"]==days[i-1], "Signal date mismatch")
            sample = returns[i-253:i-1]
            levels = np.cumprod(1+sample,axis=0)
            passing = np.flatnonzero(levels[-1] > levels[-200:].mean(axis=0))
            chosen = sorted(passing,key=lambda j:(-round(float(np.log(levels[-1,j])),12),symbols[j]))[:20]
            targets = np.zeros_like(book)
            targets[1:3,:n] = 1/n
            targets[3,n] = 1
            effects = np.zeros(n)
            if chosen:
                cov = np.atleast_2d(np.cov(sample[:,chosen],rowvar=False))
                scores = 1/np.sqrt(cov.diagonal())
                left = np.ones(len(chosen),dtype=bool)
                w = np.zeros(len(chosen))
                while left.any():
                    w[left] = (1-w[~left].sum())*scores[left]/scores[left].sum()
                    over = left & (w>.1)
                    if not over.any():
                        break
                    w[over] = .1
                    left[over] = False
                targets[0,chosen] = w
                marginal = (.8*cov+.2*np.diag(cov.diagonal()))@w
                effects[chosen] = w*marginal/(w@marginal)
            if "counts" in event:
                check(event["counts"]==dict(liquid=n,passing=len(passing),selected=len(chosen),
                                             invested=len(chosen)), "Screen counts differ")
            for j in range(4 if not fills else 2):
                gross = cash[j]+book[j].sum()
                low,high = 0.,gross
                for _ in range(60):
                    mid = (low+high)/2
                    if mid+abs(mid*targets[j]-book[j]).sum()/2000 > gross:
                        high = mid
                    else:
                        low = mid
                new = targets[j]*low
                delta = new-book[j]
                traded = abs(delta).sum()
                fees[j] += traded/2000
                turnover[j] += traded/gross
                cash[j] = low*(1-targets[j].sum())
                if j==0:
                    actual = {p["symbol"]:p for p in event["positions"]}
                    check(len(actual)==len(event["positions"]) and
                          set(actual)=={symbols[k] for k in np.flatnonzero((book[j]>0)|(new>0))},
                          "Position set differs")
                    np.testing.assert_allclose([event["fee"],event["turnover"],event["cash"]],
                                               [traded/2000,traded/gross,cash[j]/low],atol=1e-9,rtol=1e-10)
                    for k in np.flatnonzero((book[j]>0)|(new>0)):
                        p = actual[symbols[k]]
                        np.testing.assert_allclose([p["weight"],p["trade"],p["risk"]],
                                                   [targets[j,k],delta[k],effects[k]],atol=1e-8,rtol=1e-10)
                book[j] = new
            fills += 1
        wealth.append(book.sum(axis=1)+cash)
    check(fills==result["fills"]==len(result["rebalances"]), "Missing rebalances")
    years = (date.fromisoformat(days[-1])-date.fromisoformat(days[first])).days/365.25
    error = 0.
    for j,label in enumerate(labels):
        path = np.asarray(wealth)[:,j]
        observed = result["wealth"][label]
        error = max(error,float(np.max(abs(path-observed))))
        np.testing.assert_allclose(path,observed,rtol=1e-11,atol=1e-8)
        peaks = np.maximum.accumulate(np.r_[10000.,path])[1:]
        a = result["accounts"][label]
        np.testing.assert_allclose([a["ending_wealth"],a["cagr"],a["max_drawdown"],a["cost"],a["turnover"]],
                                   [path[-1],(path[-1]/10000)**(1/years)-1,max(1-path/peaks),fees[j],turnover[j]],
                                   rtol=1e-10,atol=1e-8)
    return dict(fills=fills, balances=len(wealth)*4, max_error_usd=error, funds=n)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("receipt")
    args = parser.parse_args()
    print(verify(args.root,args.receipt))
