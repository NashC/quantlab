"""Independent arithmetic for the two frozen 200-session combined-filter trials.

Reuse the qualified matrix and reviewed label inputs. Build positions from
price levels, compute Pearson correlations directly and solve fees by bisection.
"""
from datetime import date
from itertools import zip_longest

import numpy as np

from quantlab import archive_matrix, etf_lab, etf_exposures, explore_studio
from quantlab.historian import require


def targets(r, tags, i):
    past = r[i-253:i-1]
    levels = np.cumprod(1+past,axis=0)
    ranked = np.argsort(-levels[-1],kind="stable")
    passed = (levels[-1]>levels[-201]) & (levels[-1]>levels[-200:].mean(axis=0))
    top = ranked[:20]
    good = [j for j in ranked if passed[j]]
    groups = {}
    for j in good:
        groups.setdefault(tags[j]["asset"],[]).append(j)
    if "Unknown" in groups:
        groups["Unknown"] = groups.pop("Unknown")
    mixed = [j for row in zip_longest(*groups.values()) for j in row if j is not None]

    def pick(order, trim=False):
        accepted = []
        for j in order:
            if not trim:
                if sum(tags[k]["asset"]==tags[j]["asset"] for k in accepted)>=8:
                    continue
                if tags[j]["flagged"] and sum(tags[k]["flagged"] for k in accepted)>=2:
                    continue
            x = past[-63:,j]
            if not np.ptp(x) or any(np.corrcoef(x,past[-63:,k])[0,1]>.90 for k in accepted):
                continue
            accepted.append(j)
            if len(accepted)==20:
                break
        weights = dict.fromkeys(accepted,.05)
        if trim:
            for members,cap in [([j for j in accepted if tags[j]["flagged"]],.1)]+[
                    ([j for j in accepted if tags[j]["asset"]==key],.4) for key in groups]:
                total = sum(weights[j] for j in members)
                if total>cap:
                    for j in members:
                        weights[j] *= cap/total
        return weights

    focus = [j for j in top if passed[j]]
    return dict(original=dict.fromkeys(top,.05), screened=dict.fromkeys(focus,.05),
                limited=pick(focus,True),replacement=pick(good),diversified=pick(mixed))


def ledger(r, start, orders):
    assets = {}
    cash = 10000.
    path = []
    costs = 0.
    for i in range(start,len(r)+1):
        assets = {j:v*(1+r[i-1,j]) for j,v in assets.items()}
        if i in orders:
            weights = orders[i]
            gross = cash+sum(assets.values())
            lo,hi = 0.,gross
            for _ in range(55):
                x = (lo+hi)/2
                fee = .0005*sum(abs(x*weights.get(j,0)-assets.get(j,0)) for j in assets.keys()|weights.keys())
                if x+fee > gross:
                    hi=x
                else:
                    lo=x
            assets = {j:x*w for j,w in weights.items()}
            costs += fee
            cash = gross-fee-sum(assets.values())
        path.append(cash+sum(assets.values()))
    return np.array(path),costs


def verify(key):
    folder = explore_studio.DEFAULT_ROOT/"archive-matrices"
    names = archive_matrix._get(folder,key)["symbols"]
    p,r = archive_matrix._load(folder,key,names)
    meta = {x["code"]:x for x in p["instruments"]}
    tags = [etf_exposures.classify(meta[n]) for n in names]
    spec = dict(p["window"],ranking="momentum",allocation="equal",top_n=20,lookback=252,
                frequency="monthly",delay=1,fee_bp=5,benchmark="SPY",min_dollar_volume=0,
                cash_pct=0,cap_pct=100,positive=False,max_volatility=0,max_drawdown=0,sma=0)
    days = p["days"]
    first = next(i for i,d in enumerate(days) if int(d[:4])==spec["start_year"])
    plan = dict(matrix=key,name="Independent check",symbols=names,start=days[first],end=days[-1],
                settings=spec,trial=dict(execution=True,rule="both",period=200,limits=dict(asset_cap=40,flagged_cap=10,correlation=90)))
    result = etf_lab._run(folder,plan,p["creator"],frozen=True)[0]["result"]
    trial = result["trial"]
    orders = {i:targets(r,tags,i) for i in range(first,len(days)) if days[i][:7]!=days[i-1][:7]}
    paths = {}
    def check(positions, account):
        path,cost = ledger(r,first,positions)
        years = (date.fromisoformat(days[-1])-date.fromisoformat(days[first])).days/365.25
        metrics = [path[-1],cost,(path[-1]/10000)**(1/years)-1,
                   max(1-path/np.maximum.accumulate(np.r_[10000.,path])[1:])]
        np.testing.assert_allclose(metrics,[account[k] for k in ("ending_wealth","cost","cagr","max_drawdown")],
                                   atol=1e-7,rtol=0)
        return path
    spy = names.index("SPY")
    paths["benchmark"] = check({first:{spy:1.}},result["accounts"]["benchmark"])
    paths["original"] = check({i:o["original"] for i,o in orders.items()},trial["original"])
    # Rebuild each core directly from index levels, independent of Lab sizing.
    base = {names.index(s):w for s,w in (("SPY",.5),("TLT",.3),("GLD",.2))}
    from quantlab import etf_robustness
    for method in ("fixed","trend","inverse_volatility","min_variance","risk_parity"):
        mix = dict(method=method, weights={"SPY":50,"TLT":30,"GLD":20}, tactical_pct=30)
        if method in ("min_variance","risk_parity"):
            mix = dict(method=method,symbols=["GLD","SPY","TLT"],cap=60,tactical_pct=30)
        config = dict(plan,portfolio=mix)
        del config["trial"]
        test = etf_lab._run(folder,config,p["creator"],frozen=True)[0]["result"]
        core, combined = {}, {}
        for (i,o),fill in zip(orders.items(),test["rebalances"],strict=True):
            weights = base.copy()
            if "cap" in mix:
                # Recover the core from actual combined targets. Verify optimality
                # over all feasible directions without calling the sizing solver.
                target = {names.index(x["symbol"]):x["weight"] for x in fill["positions"]}
                w = np.array([(target.get(j,0)-.3*o["original"].get(j,0))/.7 for j in base])
                require(abs(w.sum()-1)<1e-10 and w.min()>=-1e-10 and w.max()<=.6+1e-10,
                        "Infeasible optimized weights")
                cov = np.cov(r[i-253:i-1,list(base)].T)
                cov = .8*cov+.2*np.diag(cov.diagonal())
                g = cov@w/(w@cov@w)
                if method=="risk_parity":
                    g -= 1/(len(w)*w)
                # Minimum linear objective over the 60%-capped 3-asset simplex.
                require(abs(g@w-np.sort(g)@np.array([.6,.4,0]))<1e-7,"Optimality gap")
                weights = dict(zip(base,w))
            if method=="trend":
                for j in base:
                    levels = np.cumprod(1+r[i-201:i-1,j])
                    if levels[-1] <= levels.mean():
                        weights[j] = 0.
            if method=="inverse_volatility":
                from statistics import stdev
                raw = {j:w/stdev(r[i-64:i-1,j].tolist()) for j,w in base.items()}
                weights = {j:w/sum(raw.values()) for j,w in raw.items()}
            core[i] = weights
            combined[i] = {j:.7*weights.get(j,0)+.3*o["original"].get(j,0)
                           for j in weights.keys()|o["original"].keys()}
        check(core,test["portfolio"]["core"])
        check({i:o["original"] for i,o in orders.items()},test["portfolio"]["tactical"])
        rebuilt = check(combined,test["accounts"]["strategy"])
        np.testing.assert_allclose(rebuilt,test["wealth"]["strategy"],rtol=0,atol=1e-7)
        report = etf_robustness.analyze(days[first:],rebuilt,paths["benchmark"])
        market = paths["benchmark"]
        daily = np.diff(rebuilt)/rebuilt[:-1]
        up = market[63:-1]>=market[:-64]
        for row,mask in zip(report["regimes"],(up,~up),strict=True):
            require(row["sessions"]==mask.sum(),"Regime count")
            np.testing.assert_allclose(row["strategy"],daily[63:][mask].mean(),rtol=0,atol=1e-10)
        np.testing.assert_allclose(np.prod([1+x["strategy"] for x in report["years"]]),
                                   rebuilt[-1]/10000,rtol=0,atol=1e-10)
        print(method,len(rebuilt),"daily values",round(rebuilt[-1],2))
    for key,row in trial["rows"].items():
        paths[key] = check({i:o[key] for i,o in orders.items()},row["account"])
        check({i:{spy:sum(o[key].values())} for i,o in orders.items()},row["market"])
        check({i:dict.fromkeys(o["original"],sum(o[key].values())/20) for i,o in orders.items()},row["matched"])
    np.testing.assert_allclose(paths["screened"],result["wealth"]["strategy"],rtol=0,atol=1e-7)
    ends = {int(d[:4]):i for i,d in enumerate(days[first:])}
    folds = trial["walk"]["folds"]
    require(len(folds)==len(ends)-2,"Incomplete folds")
    for y,fold in zip(sorted(ends)[2:],folds,strict=True):
        scores = {k:v[ends[y-1]]/(v[ends[y-3]] if y-3 in ends else 10000)-1
                  for k,v in paths.items() if k!="benchmark"}
        best = max(sorted(scores),key=scores.get)
        require(fold["winner"]==best and fold["year"]==y,"Selection mismatch")
        actual = [paths[k][ends[y]]/paths[k][ends[y-1]]-1 for k in (best,"benchmark")]
        np.testing.assert_allclose([scores[best],*actual],[fold[k] for k in
                                 ("training_return","test_return","benchmark_return")],rtol=0,atol=1e-9)
    winners = {f["year"]:f["winner"] for f in folds}
    active = {i:o[winners[int(days[i][:4])]] for i,o in orders.items() if int(days[i][:4]) in winners}
    entry = min(active)
    bil = names.index("BIL")
    reserve = {}
    for i,w in active.items():
        reserve[i] = w.copy()
        reserve[i][bil] = w.get(bil,0.) + max(0.,1-sum(w.values()))
    market,_ = ledger(r,entry,{entry:{spy:1.}})
    down = np.diff(market)<0
    for kind,targets_by_date in (("cash",active),("bil",reserve),("spy",{entry:{spy:1.}})):
        path,paid = ledger(r,entry,targets_by_date)
        account = trial["execution"]["accounts"][kind]
        np.testing.assert_allclose(path,account["wealth"],rtol=0,atol=1e-7)
        np.testing.assert_allclose(paid,account["cost"],rtol=0,atol=1e-7)
        np.testing.assert_allclose(np.min(path[252:]/path[:-252]-1),account["rolling"]["worst_252"],
                                   atol=1e-9,rtol=0)
        risk = account["rolling"]
        windows = path[252:]/path[:-252]
        market_windows = market[252:]/market[:-252]
        ratio = np.mean((np.diff(path)/path[:-1])[down])/np.mean((np.diff(market)/market[:-1])[down])
        peaks = np.maximum.accumulate(np.r_[10000., path])[1:]
        highs = np.flatnonzero(path>=peaks)
        underwater = np.diff(np.r_[-1,highs,len(path)])-1
        require(int(underwater.max())==risk["underwater_sessions"],"Underwater duration differs")
        annual = np.prod([1+x for x in account["annual"].values()])
        np.testing.assert_allclose([annual,ratio,np.mean(windows>market_windows),np.max(1-path/peaks)],
                                   [path[-1]/10000,risk["downside_capture"],risk["beat_rate"],
                                    account["max_drawdown"]],atol=1e-8,rtol=0)
        print(kind,len(path),"marks",round(path[-1],2),"fees",round(paid,2))
    print(len(names),"funds",len(orders),"decisions",len(folds),"folds verified")


if __name__ == "__main__":
    for matrix in (etf_lab.FROZEN,etf_lab.TEN_YEAR):
        verify(matrix)
