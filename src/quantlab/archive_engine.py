"""Exploratory rotation across a fixed, already qualified panel of US ETFs."""
from datetime import date

import numpy as np

from quantlab import rotation_dates
from quantlab.historian import ENCODED_SYMBOL, require


_FIELDS = {"start_year","end_year","top_n","frequency","lookback","fee_bp"}
_OPTIONAL = {"ranking", "min_dollar_volume"}
_LIQUIDITY_WINDOW = 63
_INITIAL = 10000.


def validate_settings(settings, count):
    """Check a frozen strategy independently of the input matrices."""
    from quantlab import archive_rules
    require(type(settings) is dict, "Expected strategy settings")
    if settings.keys() - (_FIELDS | _OPTIONAL):
        require(settings.keys() == _FIELDS | _OPTIONAL | archive_rules.FIELDS | {"delay","benchmark"},
                "Expected complete builder settings")
        archive_rules.validate(settings)
        require(type(settings["delay"]) is int and 1 <= settings["delay"] <= 5,
                "Choose a delay from one to five sessions")
        ticker = settings["benchmark"]
        require(type(ticker) is str and (not ticker or ENCODED_SYMBOL.fullmatch(ticker)),
                "Invalid benchmark ticker")
    else:
        require(_FIELDS <= settings.keys(), "Expected exact strategy settings")
    require(type(count) is int and 2 <= count <= 10000, "Invalid ETF count")
    rotation_dates.years(settings)
    require(type(settings["frequency"]) is str and settings["frequency"] in ("monthly", "quarterly"),
            "Unknown frequency")
    ranking = settings.get("ranking", "momentum")
    require(type(ranking) is str and ranking in ("momentum", "low_volatility", "risk_adjusted"),
            "Unknown ranking")
    for field, valid in (("lookback", (63, 126, 252)), ("fee_bp", range(101)),
                         ("top_n", range(count + 1)), ("min_dollar_volume", range(10**12 + 1))):
        value = settings.get(field, 0)
        require(type(value) is int and value in valid, f"Invalid {field}")


def _validate(days, symbols, returns, settings, dollar_volume):
    require(isinstance(symbols,(list,tuple)) and 2 <= len(symbols) <= 10000
            and all(type(s) is str and ENCODED_SYMBOL.fullmatch(s) for s in symbols)
            and sorted(set(symbols)) == list(symbols), "Require ordered unique ETF codes")
    validate_settings(settings, len(symbols))
    require(isinstance(days,(list,tuple)) and list(days) == rotation_dates.sessions(settings),
            "Require the full session calendar including warm-up")
    if dollar_volume is not None or settings.get("min_dollar_volume", 0):
        require(isinstance(dollar_volume, np.ndarray) and not np.ma.isMaskedArray(dollar_volume)
                and dollar_volume.dtype.kind in "iuf"
                and dollar_volume.shape == (len(days)-1, len(symbols))
                and np.isfinite(dollar_volume).all() and dollar_volume.min() >= 0,
                "Expected aligned finite nonnegative dollar volume")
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


def _scores(window, ranking):
    if ranking == "momentum":
        return np.log1p(window).sum(axis=0)
    volatility = window.std(axis=0, ddof=1)
    # Floating means can differ by one ulp from a repeated nonzero value.
    volatility[np.ptp(window, axis=0) == 0] = 0
    if ranking == "low_volatility":
        return -volatility
    require((volatility > 0).all(), "Risk-adjusted ranking requires positive volatility")
    return window.mean(axis=0) / volatility


def _simulate(days, symbols, returns, settings, dollar_volume):
    entry = days.index(rotation_dates.entry(settings))
    width = settings["lookback"]
    k = settings["top_n"]
    minimum = settings.get("min_dollar_volume", 0)
    ranking = settings.get("ranking", "momentum")
    rate = settings["fee_bp"]/10000
    fills = [i for i in range(entry,len(days)) if days[i][:7] != days[i-1][:7]
             and (settings["frequency"] == "monthly" or days[i][5:7] in ("01","04","07","10"))]
    funds = len(symbols)
    eligible = np.arange(funds)
    equal = np.full(funds,1/funds)
    labels = ("strategy","reset","hold")
    holdings = np.zeros((3,funds))
    costs, turnover = np.zeros(3), np.zeros(3)
    paths = np.empty((3,len(days)-entry))
    for i, stop in zip(fills, fills[1:]+[len(days)], strict=True):
        # Row i-1 earns through fill close i and cannot inform either filter.
        if minimum:
            recent = dollar_volume[i-1-_LIQUIDITY_WINDOW:i-1]
            eligible = np.flatnonzero(recent.mean(axis=0, dtype=np.float64) >= minimum)
            require(len(eligible) >= max(2, k), f"Too few liquid ETFs at {days[i]}")
            equal = np.zeros(funds)
            equal[eligible] = 1 / len(eligible)
        target = equal
        if 0 < k < len(eligible):
            window = returns[i-1-width:i-1]
            scores = _scores(window if len(eligible) == funds else window[:, eligible], ranking)
            picked = eligible[np.argsort(-scores.round(12), kind="stable")[:k]]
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


def run(days, symbols, returns, settings, *, dollar_volume=None, benchmark=None):
    """Simple close-to-close total returns. Row zero ends on days[1].

    Filter by the prior 63 sessions' mean dollar volume, aligned to returns.
    Rank through the prior close by summed log growth, lowest daily sample
    volatility, or daily mean simple return divided by sample volatility.
    Round scores to 12 places with ties in ticker order. Reset weights cover
    liquid funds each fill. Buy and hold keeps the initial liquid basket.
    All accounts start in cash, pay on both trade legs
    including entry, and end marked without liquidation. Turnover is cumulative
    absolute traded dollars divided by pre-trade wealth at each fill.
    """
    _validate(days, symbols, returns, settings, dollar_volume)
    if dollar_volume is not None:
        dollar_volume = np.asarray(dollar_volume)
    try:
        with np.errstate(over="raise",under="raise",invalid="raise",divide="raise"):
            if "allocation" in settings:
                from quantlab.archive_strategy import simulate
                return simulate(days, symbols, np.asarray(returns), settings, dollar_volume, benchmark)
            return _simulate(days, symbols, np.asarray(returns), settings, dollar_volume)
    except FloatingPointError as exc:
        raise ValueError("Input matrix exceeds numerical range") from exc
