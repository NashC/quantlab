"""Exploratory rotation across a fixed, already qualified panel of US ETFs."""
from datetime import date

import numpy as np

from quantlab import rotation_dates
from quantlab.historian import ENCODED_SYMBOL, require


_FIELDS = {"start_year","end_year","top_n","frequency","lookback","fee_bp"}
_INITIAL = 10000.


def _validate(days, symbols, returns, settings):
    require(type(settings) is dict and settings.keys() == _FIELDS, "Expected exact strategy settings")
    require(isinstance(days,(list,tuple)) and list(days) == rotation_dates.sessions(settings),
            "Require the full session calendar including warm-up")
    require(isinstance(symbols,(list,tuple)) and 1 <= len(symbols) <= 10000
            and all(type(s) is str and ENCODED_SYMBOL.fullmatch(s) for s in symbols)
            and sorted(set(symbols)) == list(symbols), "Require ordered unique ETF codes")
    require(settings["frequency"] in ("monthly","quarterly"), "Unknown frequency")
    for field, valid in (("lookback",(63,126,252)), ("fee_bp",range(101)),
                         ("top_n",range(len(symbols)+1))):
        require(type(settings[field]) is int and settings[field] in valid, f"Invalid {field}")
    require(isinstance(returns,np.ndarray) and not np.ma.isMaskedArray(returns)
            and returns.dtype == np.float64 and returns.shape == (len(days)-1,len(symbols))
            and np.isfinite(returns).all() and returns.min() > -1,
            "Expected complete, finite simple returns greater than -100%")


def _trade(marked, weights, rate, initial):
    gross = _INITIAL if initial else float(marked.sum())
    # Solve post-fee target wealth. The contraction factor is at most 1%.
    net = gross
    for _ in range(12):
        traded = float(np.abs(weights*net-marked).sum())
        new = gross-rate*traded
        if abs(new-net) <= gross*1e-14:
            net = new
            break
        net = new
    allocation = weights*net
    traded = float(np.abs(allocation-marked).sum())
    require(gross > 0 and net > 0 and abs(allocation.sum()+rate*traded-gross) <= gross*1e-12,
            "Unbalanced execution")
    return allocation, rate*traded, traded/gross


def _simulate(days, symbols, returns, settings):
    entry = days.index(rotation_dates.entry(settings))
    width = settings["lookback"]
    k = settings["top_n"] or len(symbols)
    rate = settings["fee_bp"]/10000
    fills = [i for i in range(entry,len(days)) if days[i][:7] != days[i-1][:7]
             and (settings["frequency"] == "monthly" or days[i][5:7] in ("01","04","07","10"))]
    funds = len(symbols)
    equal = np.full(funds,1/funds)
    labels = ("strategy","reset","hold")
    holdings = np.zeros((3,funds))
    costs, turnover = np.zeros(3), np.zeros(3)
    paths = np.empty((3,len(days)-entry))
    for i, stop in zip(fills, fills[1:]+[len(days)], strict=True):
        target = equal
        if k < funds:
            # Row i-1 earns through fill close i and cannot inform this selection.
            scores = np.log1p(returns[i-1-width:i-1]).sum(axis=0)
            picked = np.argsort(-scores.round(12),kind="stable")[:k]
            target = np.zeros(funds)
            target[picked] = 1/k
        for j, weights in enumerate((target,equal,equal)):
            if j == 2 and i != entry:
                continue
            holdings[j], fee, volume = _trade(holdings[j],weights,rate,i == entry)
            costs[j] += fee
            turnover[j] += volume
        # Carry old holdings through the next fill, then overwrite that mark net of fees.
        paths[:,i-entry] = holdings.sum(axis=1)
        last = min(stop,len(days)-1)
        if last > i:
            growth = np.cumprod(1+returns[i:last],axis=0)
            paths[:,i-entry+1:last-entry+1] = np.einsum("ij,tj->it",holdings,growth)
            holdings *= growth[-1]
    require(np.isfinite(paths).all() and paths.min()>0, "Invalid wealth trajectory")
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[entry])).days
    accounts = {}
    for j,name in enumerate(labels):
        z = paths[j]
        peaks = np.maximum(_INITIAL,np.maximum.accumulate(z))
        accounts[name] = dict(ending_wealth=float(z[-1]), cagr=float((z[-1]/_INITIAL)**(365.25/elapsed)-1),
                              max_drawdown=float((1-z/peaks).max()), cost=float(costs[j]),
                              turnover=float(turnover[j]))
        require(all(np.isfinite(v) for v in accounts[name].values()), "Nonfinite portfolio metrics")
    return dict(accounts=accounts, days=list(days[entry:]), wealth=dict(zip(labels,paths.tolist())),
                fills=len(fills), universe_size=funds, retrospective=True, research_authorized=False)


def run(days, symbols, returns, settings):
    """Simple close-to-close total returns. Row zero ends on days[1].

    Rank summed log growth through the prior close, rounded to 12 places with
    ties in ticker order. All accounts start in cash, pay on both trade legs
    including entry, and end marked without liquidation. Turnover is cumulative
    absolute traded dollars divided by pre-trade wealth at each fill.
    """
    _validate(days,symbols,returns,settings)
    try:
        with np.errstate(over="raise",under="raise",invalid="raise",divide="raise"):
            return _simulate(days,symbols,np.asarray(returns),settings)
    except FloatingPointError as exc:
        raise ValueError("Return matrix exceeds numerical range") from exc
