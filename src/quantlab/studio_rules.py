"""P60 configurable monthly momentum with fixed dates and two passive controls."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab import momentum_verify, strategy_account, strategy_rules, strategy_walk
from quantlab.calendar import xnys
from quantlab.historian import require

_FIXED = dict(schema=1, reserve="BIL", signal="momentum", rebalance="monthly", fill="next_close")
_NUMBERS = {"lookback": (63, 126, 252), "cap_pct": range(1, 101), "fee_bp": range(101)}
SYMBOLS = ("SPY", "QQQ", "GLD", "EFA")


def validate(spec):
    """Reject unknown fields, implicit conversions and unsupported combinations."""
    require(type(spec) is dict and spec.keys() == {*_FIXED, *_NUMBERS, "symbol"},
            "Expected the exact strategy studio settings")
    for field, expected in _FIXED.items():
        require(type(spec[field]) is type(expected) and spec[field] == expected, f"Invalid {field}")
    for field, choices in _NUMBERS.items():
        require(type(spec[field]) is int and spec[field] in choices, f"Invalid {field}")
    require(type(spec["symbol"]) is str and spec["symbol"] in SYMBOLS, "Invalid symbol")
    return spec.copy()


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
        expected = {day: cap if prod(factors[symbol][i-1-n:i-1]) > 1 else D(0)
                    for i, day, _ in timeline if days[i-1][:7] != day[:7]}
        require(len(expected) == 108 and targets == expected, "Studio momentum decision mismatch")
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
            statistic, _ = strategy_rules.signal("momentum", levels, lookback=n)
            # Preserve P56's serialized signal-weight precision for exact replay.
            targets[day] = (cap if statistic > 0 else D(0)).quantize(D("1e-12"))
    orders = dict(strategy=targets, benchmark={min(targets): cap}, monthly=dict.fromkeys(targets, cap))
    accounts = {key: strategy_account.ledger(panel, weights, symbol=symbol, fee_bp=str(spec["fee_bp"]))
                for key, weights in orders.items()}
    _verify(panel, spec, targets, accounts)
    return targets, accounts
