"""Additive dollar attribution of P6 executions on shared simple returns."""

from collections.abc import Mapping, Sequence
from decimal import Context, Decimal, localcontext
from math import isfinite

from quantlab.execution import ExecutionResult
from quantlab.portfolio import ONE, ZERO


def _check(actual, expected, scale):
    if (not isinstance(actual, Decimal) or not actual.is_finite()
            or abs(actual - expected) > scale * Decimal("1e-43")):
        raise ValueError("Attribution failed to reconcile with execution")


def _metrics(result, symbol, gross, traded):
    commission = traded * result.commission_bps / 10000
    spread = traded * result.half_spread_bps[symbol] / 10000
    slippage = traded * result.slippage_bps / 10000
    fees = commission + spread + slippage
    net = gross - fees
    return dict(gross=gross, fees=fees, net=net, traded=traded, commission=commission,
                spread=spread, slippage=slippage, contribution=net / result.starting_cash)


def _sum(rows):
    return {key: sum(row[key] for row in rows) for key in rows[0]}


def _path(returns, result, symbols, starts):
    """Book returns before changing periods, then charge the new period's trades."""
    rates = result.half_spread_bps
    if (not symbols or not result.ledger or set(rates) != symbols
            or returns is not None and len(result.ledger) != len(returns) + 1):
        raise ValueError("Attribution requires identical symbols and horizons")
    if type(result.delay) is not int or result.delay < 0:
        raise ValueError("Invalid execution delay")
    last = len(result.ledger) - 1
    if (any(type(i) is not int or not 0 < i <= last or i + result.delay <= last for i in result.unfilled)
            or tuple(sorted(set(result.unfilled))) != result.unfilled):
        raise ValueError("Invalid outstanding execution schedule")
    for spread in rates.values():
        bps = (result.commission_bps, result.slippage_bps, spread)
        if any(not isinstance(v, Decimal) or not v.is_finite() or v < ZERO for v in bps) or sum(bps) >= 10000:
            raise ValueError("Invalid attribution cost rates")

    previous = dict.fromkeys(symbols, ZERO)
    gross = dict.fromkeys(symbols, ZERO)
    traded = dict.fromkeys(symbols, ZERO)
    periods = [(gross, traded)]
    peak = result.starting_cash
    for i, mark in enumerate(result.ledger):
        if mark.index != i or any(set(row) != symbols for row in (mark.marked, mark.trades, mark.holdings)):
            raise ValueError("Incompatible execution ledger")
        if any(not v.is_finite() or v < ZERO for v in mark.marked.values()):
            raise ValueError("Invalid marked holdings")
        if mark.decision is not None and (
            type(mark.decision) is not int
            or i and (mark.decision <= 0 or mark.decision + result.delay != i)
        ):
            raise ValueError("Execution timing differs from the fill schedule")
        if i:
            for s in symbols:
                if returns is not None and mark.marked[s] != previous[s] * (ONE + returns[i - 1][s]):
                    raise ValueError("Positions did not earn the shared returns")
                gross[s] += mark.marked[s] - previous[s]
        elif any(mark.marked.values()) or mark.decision != 0:
            raise ValueError("Invalid entry mark")
        if i and i in starts:
            gross = dict.fromkeys(symbols, ZERO)
            traded = dict.fromkeys(symbols, ZERO)
            periods.append((gross, traded))

        for s in symbols:
            if (not mark.holdings[s].is_finite() or mark.holdings[s] < ZERO
                    or mark.trades[s] != mark.holdings[s] - mark.marked[s]):
                raise ValueError("Invalid signed execution trade")
            traded[s] += abs(mark.trades[s])
        previous = mark.holdings
        wealth = sum(previous.values())
        before = sum(mark.marked.values()) if i else result.starting_cash
        volume = sum(map(abs, mark.trades.values()))
        if before <= ZERO or wealth <= ZERO or (volume and mark.decision is None):
            raise ValueError("Invalid wealth or unscheduled trade")
        _check(mark.wealth, wealth, before)
        _check(mark.traded, volume, before)
        _check(mark.commission, volume * result.commission_bps / 10000, before)
        _check(mark.slippage, volume * result.slippage_bps / 10000, before)
        _check(mark.spread, sum(abs(mark.trades[s]) * rates[s] for s in symbols) / 10000, before)
        _check(mark.fees, mark.commission + mark.slippage + mark.spread, before)
        _check(wealth + mark.fees, before, before)
        peak = max(peak, wealth)

    windows = [{s: _metrics(result, s, g[s], t[s]) for s in symbols} for g, t in periods]
    assets = {s: _sum([w[s] for w in windows]) for s in symbols}
    total = _sum(list(assets.values()))
    for key in ("traded", "fees", "commission", "slippage", "spread"):
        _check(getattr(result, key), total[key], peak)
    _check(result.ending_wealth, wealth, peak)
    _check(total["net"], wealth - result.starting_cash, peak)
    return assets, windows


def verify_accounting(result: ExecutionResult) -> None:
    """Verify trades, timing, fees and balances when only marked holdings are available."""
    with localcontext(Context(prec=50)):
        if not result.starting_cash.is_finite() or result.starting_cash <= ZERO:
            raise ValueError("Invalid starting cash")
        _path(None, result, result.half_spread_bps.keys(), {0})


def _numbers(metrics):
    values = {key: float(v) for key, v in metrics.items()}
    if not all(map(isfinite, values.values())):
        raise ValueError("Attribution exceeds dashboard precision")
    return values


def _summary(left, right=None):
    if right is None:
        return dict(assets={s: _numbers(row) for s, row in left.items()},
                    total=_numbers(_sum(list(left.values()))))

    def pair(a, b):
        active = {k: a[k] - b[k] for k in a}
        return dict(candidate=_numbers(a), benchmark=_numbers(b), active=_numbers(active))

    return dict(assets={s: pair(left[s], right[s]) for s in left},
                total=pair(_sum(list(left.values())), _sum(list(right.values()))))


def _period_metrics(result, rows, start, stop, final):
    # The denominator for a holding-period return differs from original cash.
    # Use the same candidate boundaries even if a benchmark trades between them.
    opening = sum(result.ledger[start].marked.values()) if start else result.starting_cash
    closing = result.ending_wealth if final else sum(result.ledger[stop].marked.values())
    _check(sum(row["net"] for row in rows.values()), closing - opening, max(opening, closing))
    return {s: dict(row, period_contribution=row["net"] / opening) for s, row in rows.items()}


def _report(returns, candidate, benchmark, periods):
    with localcontext(Context(prec=50)):
        cash = candidate.starting_cash
        if (not cash.is_finite() or cash <= ZERO
                or benchmark is not None and cash != benchmark.starting_cash):
            raise ValueError("Attribution requires matching positive starting cash")
        symbols = candidate.half_spread_bps.keys()
        if not symbols or any(
            not isinstance(row, Mapping) or row.keys() != symbols
            or any(not isinstance(r, Decimal) or not r.is_finite() or r <= -ONE for r in row.values())
            for row in returns
        ):
            raise ValueError("Expected shared finite returns for all symbols")
        fills = [m for m in candidate.ledger if m.decision is not None]
        starts = {m.index for m in fills} if periods else {0}
        left, left_windows = _path(returns, candidate, symbols, starts)
        if benchmark is None:
            right, right_windows = None, [None] * len(left_windows)
        else:
            right, right_windows = _path(returns, benchmark, symbols, starts)
        summary = _summary(left, right)
        if periods:
            ends = [m.index for m in fills[1:]] + [len(returns)]
            summary["periods"] = []
            for m, end, a, b in zip(fills, ends, left_windows, right_windows, strict=True):
                final = m is fills[-1]
                a = _period_metrics(candidate, a, m.index, end, final)
                if benchmark is not None:
                    b = _period_metrics(benchmark, b, m.index, end, final)
                summary["periods"].append(dict(start=m.index, through=end, scheduled=m.decision, **_summary(a, b)))
        return summary


def contributions(
    returns: Sequence[Mapping[str, Decimal]], result: ExecutionResult, *, periods: bool = False,
) -> dict:
    """Reconcile per-asset net dollar gains and fractions of starting cash to a P6 execution."""
    return _report(returns, result, None, periods)


def attribution(
    returns: Sequence[Mapping[str, Decimal]], candidate: ExecutionResult, benchmark: ExecutionResult,
    *, periods: bool = False,
) -> dict:
    """Compare net dollar gains by asset. Active means candidate minus benchmark.

    Contributions divide dollar gains by the original cash, even within periods.
    Periods split both ledgers at candidate fills, before trading at that close.
    Matched execution assumptions are the caller's choice. Dates must be aligned
    upstream because execution ledgers carry close indices only.
    """
    return _report(returns, candidate, benchmark, periods)
