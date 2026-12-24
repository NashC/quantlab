"""Trade the previously selected candidate at each scheduled close, carrying positions."""
import numpy as np

from quantlab import etf_reserve, etf_rolling
from quantlab.historian import require


def execute(days, returns, spy, targets, folds, fee_bp, bil):
    """Hold cash before the first test fill. Compare SPY from that same close.

    Each winner comes from etf_walk's two completed years. Annual changes are
    executed at the first fill of the next year, after prior holdings have
    earned their overnight return. The BIL sensitivity freezes winner choices.
    """
    if not folds:
        return None
    winners = {f["year"]:f["winner"] for f in folds}
    require(len(winners)==len(folds) and sorted(winners)==list(range(min(winners),max(winners)+1)),
            "Need consecutive annual choices")
    positions = [i for i,d in enumerate(days) if int(d[:4]) in winners]
    require({int(days[i][:4]) for i in positions} == set(winners), "Missing annual price window")
    require(returns.ndim == 2 and len(returns)==len(days)-1 and spy.shape==(len(days)-1,),
            "Misaligned comparison returns")
    require(all(k in targets for k in winners.values()), "Missing candidate schedule")
    reference = set(targets[next(iter(winners.values()))])
    require(all(set(targets[k])==reference for k in set(winners.values())),
            "Inconsistent strategy fill dates")
    first, last = positions[0],positions[-1]
    dates = days[first:last+1]
    selected = {}
    changes = []
    prior = None
    for i in positions:
        year = int(days[i][:4])
        choice = winners[year]
        require(choice in targets, "Missing candidate schedule")
        if i==first or days[i-1][:4]!=days[i][:4]:
            require(i>0 and i in targets[choice], "Missing first test fill")
            changes.append(dict(signal=days[i-1],fill=days[i],winner=choice,
                                switched=prior is not None and prior!=choice))
            prior = choice
        if i in targets[choice]:
            selected[i-first] = targets[choice][i]
    benchmark = etf_reserve.simulate(dates,spy[first:last,None],{0:np.ones(1)},fee_bp)
    results = {"spy":benchmark}
    for label,index in (("cash",None),("bil",bil)):
        if label=="bil" and index is None:
            continue
        results[label] = etf_reserve.simulate(dates,returns[first:last],selected,fee_bp,reserve=index)
    for account in results.values():
        path = account["wealth"]
        account["rolling"] = etf_rolling.summarize(dates,path,benchmark["wealth"])
        account["annual"] = {}
        for year in winners:
            indices = [i for i,d in enumerate(dates) if int(d[:4])==year]
            initial = path[indices[0]-1] if indices[0] else 10000.
            account["annual"][str(year)] = path[indices[-1]]/initial-1
    return dict(start=dates[0],end=dates[-1],changes=changes,accounts=results,
                fills=len(selected), switches=sum(x["switched"] for x in changes))
