"""P60 configurable monthly strategies with fixed dates and two passive controls."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from itertools import accumulate
from math import prod
from operator import mul
import re

from quantlab import momentum_verify, strategy_account, strategy_rules, strategy_walk
from quantlab.calendar import xnys
from quantlab.historian import require

_FIXED = dict(schema=1, reserve="BIL", rebalance="monthly", fill="next_close")
_NUMBERS = {"lookback": (63, 126, 252), "cap_pct": range(1, 101), "fee_bp": range(101)}
SYMBOLS = ("SPY", "QQQ", "GLD", "EFA")


def validate(spec):
    """Reject unknown fields, implicit conversions and unsupported combinations."""
    require(type(spec) is dict and type(spec.get("signal")) is str
            and spec["signal"] in ("momentum", "trend", "volatility"), "Invalid signal")
    numbers = dict(_NUMBERS)
    if spec["signal"] == "volatility":
        numbers["target_pct"] = range(1, 51)
    require(spec.keys() == {*_FIXED, *numbers, "symbol", "signal"},
            "Expected the exact strategy studio settings")
    for field, expected in _FIXED.items():
        require(type(spec[field]) is type(expected) and spec[field] == expected, f"Invalid {field}")
    for field, choices in numbers.items():
        require(type(spec[field]) is int and spec[field] in choices, f"Invalid {field}")
    require(type(spec["symbol"]) is str and spec["symbol"] != "BIL"
            and re.fullmatch(r"[A-Z][A-Z0-9]{0,9}", spec["symbol"]), "Invalid symbol")
    return spec.copy()


def _raw_target(spec, factors, cap):
    """Use exact raw factors, excluding the return on the fill date."""
    if spec["signal"] == "momentum":
        return cap if prod(factors) > 1 else D(0)
    n = len(factors)
    if spec["signal"] == "trend":
        levels = list(accumulate(factors, mul))
        return cap if n * levels[-1] > sum(levels) else D(0)
    # Variance is invariant to subtracting 1 from every growth factor.
    variance = (n * sum(x*x for x in factors) - sum(factors)**2) / (n * (n-1))
    if not variance:
        return cap
    annual = (D(252) * variance.numerator / variance.denominator).sqrt()
    return min(cap, D(spec["target_pct"]) / (100 * annual)).quantize(D("1e-12"))


def _verify(panel, spec, targets, accounts):
    """Rebuild dates, raw growth signs and all three accounts independently."""
    start, end = date(2015, 12, 31), date(2025, 12, 31)
    calendar = xnys(start, end)
    stamps = calendar.sessions_in_range(start, end)
    days = [stamp.date().isoformat() for stamp in stamps]
    timeline = [(i, day, calendar.session_close(stamps[i]).isoformat())
                for i, day in enumerate(days) if day >= "2017-01-01"]
    symbol = spec["symbol"]
    n = spec["lookback"]
    with localcontext(Context(prec=90)):
        factors = {s: momentum_verify._reconstruct(rows, days, s) for s, rows in panel.items()}
        growth = {s: [D(x.numerator) / x.denominator for x in series] for s, series in factors.items()}
        cap = D(spec["cap_pct"]) / 100
        expected = {day: _raw_target(spec, factors[symbol][i-1-n:i-1], cap)
                    for i, day, _ in timeline if days[i-1][:7] != day[:7]}
        require(len(expected) == 108 and targets == expected, "Studio strategy decision mismatch")
        fixed = {symbol: cap, "BIL": 1-cap}
        plans = dict(strategy={day: {symbol: w, "BIL": 1-w} for day, w in expected.items()},
                     benchmark={timeline[0][1]: fixed}, monthly=dict.fromkeys(expected, fixed))
        require(accounts.keys() == plans.keys(), "Incomplete studio controls")
        for key, weights in plans.items():
            momentum_verify._check(accounts[key], key, D(spec["fee_bp"])/10000, weights,
                                   panel, growth, timeline)


def evaluate(panel, spec):
    """Score the P56 calendar. Each signal uses only levels before the fill."""
    spec = validate(spec)
    symbol = spec["symbol"]
    days = strategy_walk.sessions()
    require(isinstance(panel, dict) and panel.keys() == {symbol, "BIL"}
            and all(isinstance(rows, list) and len(rows) == len(days)
                    and all(isinstance(r, dict) and r.get("date") == d for r, d in zip(rows, days))
                    for rows in panel.values()), "Expected complete ETF and BIL histories")
    positions = {d: i for i, d in enumerate(days)}
    n = spec["lookback"]
    targets = {}
    with localcontext(Context(prec=50)):
        cap = D(spec["cap_pct"]) / 100
        for slot in strategy_walk.schedule(days, "momentum"):
            day = slot["fill_date"]
            i = positions[day]
            levels = tuple(D(row["total_index"]) for row in panel[symbol][i-n-1:i])
            if spec["signal"] == "trend":
                # The first level is needed only by the return-based rules.
                # Center before summation so a constant 50-digit level is an exact tie.
                weight = cap if sum(levels[-1] - x for x in levels[1:]) > 0 else D(0)
            else:
                statistic, _ = strategy_rules.signal(spec["signal"], levels, lookback=n)
                if spec["signal"] == "momentum":
                    weight = cap if statistic > 0 else D(0)
                else:
                    target = D(spec["target_pct"]) / 100
                    weight = min(cap, target / statistic) if statistic else cap
            # Preserve P56's serialized signal-weight precision for exact replay.
            targets[day] = weight.quantize(D("1e-12"))
    orders = dict(strategy=targets, benchmark={min(targets): cap}, monthly=dict.fromkeys(targets, cap))
    accounts = {key: strategy_account.ledger(panel, weights, symbol=symbol, fee_bp=str(spec["fee_bp"]))
                for key, weights in orders.items()}
    _verify(panel, spec, targets, accounts)
    return targets, accounts
