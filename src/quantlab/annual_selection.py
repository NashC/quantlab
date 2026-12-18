"""P26 annual decisions from trailing drawdowns of the replayed 5 bp P25 accounts."""

from bisect import bisect_left
from decimal import Context, Decimal as D, InvalidOperation, localcontext

from quantlab import strategy_walk
from quantlab.allocation_grid import WEIGHTS
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.research_engine import _ledger_number

_YEARS = range(2020, 2026)
_TOLERANCE = D("1e-40")


def _gap(pair):
    raw = pair.get("drawdown_relief") if isinstance(pair, dict) else None
    require(isinstance(raw, str), "Missing allocation drawdown comparison")
    try:
        gap = D(raw)
    except InvalidOperation as exc:
        raise ValueError("Invalid allocation drawdown comparison") from exc
    require(gap.is_finite() and -1 <= gap <= 1, "Invalid allocation drawdown comparison")
    return gap


def select(analysis, days):
    """Choose once per year. The caller authenticates the original 5 bp case."""
    require(days == strategy_walk.sessions(), "Expected the full P25 session calendar")
    windows = analysis.get("windows") if isinstance(analysis, dict) else None
    require(isinstance(windows, list) and len(windows) == 73 and analysis.get("tolerance") == "1e-40",
            "Expected the original P25 windows and tolerance")
    decisions = []
    for index, year in enumerate(_YEARS):
        # January 2017 to December 2019 is window zero. Step by twelve months.
        window = windows[index * 12]
        start = days[bisect_left(days, str(year - 3))]
        fill = bisect_left(days, str(year))
        through = days[fill - 1]
        require(isinstance(window, dict) and window.get("start") == start and window.get("through") == through
                and isinstance(window.get("pairs"), dict), "Incorrect annual training interval")
        # P25 records fixed loss minus recent loss. Ignore all growth and outcome fields.
        eligible = [p for p in WEIGHTS if _gap(window["pairs"].get(f"fixed_{p}")) <= _TOLERANCE]
        decisions.append(dict(year=year, start=start, through=through, fill_date=days[fill],
                              eligible_percent=eligible, weight_percent=max(eligible, default=0),
                              fallback=not eligible))
    return decisions


def _loss(rows, start, stop):
    peak = _ledger_number(rows[start - 1], "wealth_usd") if start else D(10000)
    require(peak > 0, "Invalid preceding wealth")
    worst = D(0)
    for i in range(start, stop):
        mark = _ledger_number(rows[i], "wealth_usd")
        require(mark > 0, "Invalid training wealth")
        peak = max(peak, mark)
        worst = max(worst, 1 - mark / peak)
    return worst


def verify(choices, ledgers):
    """Independently confirm all choices and exclusions from continuing daily accounts."""
    require(isinstance(choices, list) and len(choices) == 6, "Expected six annual decisions")
    days = [d for d in strategy_walk.sessions() if d >= "2017-01-01"]
    first = {int(d[:4]): i for i, d in enumerate(days) if i == 0 or d[:4] != days[i - 1][:4]}
    grid = range(0, 81, 10)
    for key in ("ewma", *(f"fixed_{p}" for p in grid)):
        rows = ledgers.get(key) if isinstance(ledgers, dict) else None
        require(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(row, dict) and row.get("date") == day
                        for row, day in zip(rows, days, strict=True)), "Incorrect P25 ledger calendar")
    with localcontext(Context(prec=80)):
        for year, decision in enumerate(choices, 2020):
            start, stop = first[year - 3], first[year]
            reference = _loss(ledgers["ewma"], start, stop)
            eligible = [p for p in grid if _loss(ledgers[f"fixed_{p}"], start, stop) - reference <= _TOLERANCE]
            expected = dict(year=year, start=days[start], through=days[stop - 1], fill_date=days[stop],
                            eligible_percent=eligible, weight_percent=eligible[-1] if eligible else 0,
                            fallback=not eligible)
            # Canonical bytes distinguish booleans from integer weights.
            require(json_bytes(decision) == json_bytes(expected), f"Annual decision differs from daily marks in {year}")
