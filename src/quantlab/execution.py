"""Close-to-close execution on invented returns, with proportional costs per leg."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext

from quantlab.portfolio import ONE, ZERO, ordered_weights


@dataclass(frozen=True, slots=True)
class ExecutionMark:
    index: int
    decision: int | None
    marked: dict[str, Decimal]
    trades: dict[str, Decimal]
    holdings: dict[str, Decimal]
    wealth: Decimal
    fees: Decimal
    traded: Decimal
    drawdown: Decimal
    commission: Decimal
    spread: Decimal
    slippage: Decimal
    turnover: Decimal


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    starting_cash: Decimal
    delay: int
    commission_bps: Decimal
    half_spread_bps: dict[str, Decimal]
    slippage_bps: Decimal
    ledger: tuple[ExecutionMark, ...]
    unfilled: tuple[int, ...]
    fees: Decimal
    commission: Decimal
    spread: Decimal
    slippage: Decimal
    traded: Decimal
    turnover: Decimal
    max_drawdown: Decimal
    ending_wealth: Decimal


@dataclass(frozen=True, slots=True)
class HoldingPeriod:
    scheduled: int
    filled: int
    through: int
    traded: Decimal
    fees: Decimal
    net_return: Decimal


def holding_periods(result: ExecutionResult) -> tuple[HoldingPeriod, ...]:
    """Attribute each charge and subsequent P&L to the target actually filled.

    Boundaries use wealth immediately before each trade. The previous mix earns
    through the next fill close but does not pay for the incoming target.
    A last-close fill can therefore have zero holding time and a negative return.
    """
    fills = [m for m in result.ledger if m.decision is not None]
    with localcontext(Context(prec=50)):
        bases = [result.starting_cash, *(sum(m.marked.values()) for m in fills[1:])]
        stops = [m.index for m in fills[1:]] + [result.ledger[-1].index]
        ends = bases[1:] + [result.ending_wealth]
        return tuple(HoldingPeriod(m.decision, m.index, stop, m.traded, m.fees, end / base - ONE)
                     for m, base, end, stop in zip(fills, bases, ends, stops, strict=True))


def _finite(value):
    return isinstance(value, Decimal) and value.is_finite()


def _rate(bps):
    if not _finite(bps) or not ZERO <= bps < 10000 or (bps / 10000) * 10000 != bps:
        raise ValueError("Use finite nonnegative Decimal basis points below 10000 within accounting precision")
    return bps / 10000


def _fill(marked, target, pretrade, rates, tolerance):
    # Solve x + sum(r_i * |w_i * x - m_i|) = pretrade for investable
    # wealth x. The left side strictly increases since every r_i < 1.
    if all(abs(target[s] * pretrade - marked[s]) <= tolerance for s in marked):
        return marked.copy()
    buys = {s for s in marked if target[s] * pretrade > marked[s]}
    while True:
        # Solve the linear branch for the current buy/sell partition. Fees
        # can turn a marginal buy into a sale, decreasing x further.
        signed = {s: rates[s] if s in buys else -rates[s] for s in marked}
        invested = (pretrade + sum(marked[s] * signed[s] for s in marked)) / (
            ONE + sum(target[s] * signed[s] for s in marked)
        )
        after = {s: target[s] * invested for s in marked}
        removed = {s for s in buys if after[s] < marked[s]}
        if not removed:
            return after
        buys -= removed


def execute(
    returns: Sequence[Mapping[str, Decimal]],
    targets: Mapping[int, Mapping[str, Decimal]], *,
    delay: int = 0,
    starting_cash: Decimal = Decimal("100000"),
    commission_bps: Decimal = ZERO,
    half_spread_bps: Mapping[str, Decimal] | None = None,
    slippage_bps: Decimal = ZERO,
) -> ExecutionResult:
    """Apply precomputed synthetic target weights at close indices 0..len(returns).

    The starting allocation is known before entry and fills at close zero.
    Later decisions fill at decision + delay, after that close's return,
    without canceling earlier requests. Outstanding decisions are reported
    by index and incur no costs. Holdings remain invested at the final mark.

    Each leg pays commission, asset half spread and adverse slippage on its
    absolute USD notional. Turnover includes entry and counts both legs,
    divided by pretrade wealth at each fill. Drawdowns are nonpositive and
    start against the original cash peak, before entry charges.
    """
    if not isinstance(returns, Sequence) or isinstance(returns, (str, bytes)):
        raise ValueError("Expected a sequence of simple return mappings")
    if type(delay) is not int or delay < 0:
        raise ValueError("Delay must be a nonnegative integer session count")
    if not _finite(starting_cash) or starting_cash <= ZERO:
        raise ValueError("Expected positive finite Decimal starting cash")
    if (not isinstance(targets, Mapping) or 0 not in targets
            or any(type(k) is not int or not 0 <= k <= len(returns) for k in targets)):
        raise ValueError("Use decision indices from 0 through the final close, including entry at 0")
    symbols, _ = ordered_weights(targets[0])
    universe = set(symbols)
    fills = {}
    unfilled = []
    for decision in sorted(targets):
        names, weights = ordered_weights(targets[decision])
        if names != symbols:
            raise ValueError("Every target must cover the same symbols")
        index = decision + delay if decision else 0
        if index > len(returns):
            unfilled.append(decision)
        else:
            fills[index] = decision, dict(zip(names, weights, strict=True))
    if half_spread_bps is None:
        half_spread_bps = dict.fromkeys(symbols, ZERO)
    if not isinstance(half_spread_bps, Mapping) or set(half_spread_bps) != universe:
        raise ValueError("Half spreads must cover exactly the target symbols")

    with localcontext(Context(prec=50)):
        commission_rate = _rate(commission_bps)
        slippage_rate = _rate(slippage_bps)
        spreads = {s: _rate(half_spread_bps[s]) for s in symbols}
        rates = {s: commission_rate + slippage_rate + spreads[s] for s in symbols}
        if max(rates.values()) >= ONE:
            raise ValueError("Combined costs per leg must be below 10000 basis points")
        ledger = []
        peak = starting_cash
        holdings = dict.fromkeys(symbols, ZERO)
        for index in range(len(returns) + 1):
            if index:
                row = returns[index - 1]
                if (not isinstance(row, Mapping) or set(row) != universe
                        or any(not _finite(r) or r <= -ONE for r in row.values())):
                    raise ValueError("Each return row needs a finite Decimal above -1 for every symbol")
                marked = {s: holdings[s] * (ONE + row[s]) for s in symbols}
            else:
                marked = holdings
            funding = starting_cash if not index else ZERO
            pretrade = sum(marked.values()) + funding
            tolerance = pretrade * Decimal("1e-45")
            decision, target = fills.get(index, (None, None))
            holdings = marked.copy() if target is None else _fill(marked, target, pretrade, rates, tolerance)
            trades = {s: holdings[s] - marked[s] for s in symbols}
            traded = sum(abs(value) for value in trades.values())
            commission = commission_rate * traded
            slippage = slippage_rate * traded
            spread = sum(spreads[s] * abs(trades[s]) for s in symbols)
            fees = commission + spread + slippage
            wealth = sum(holdings.values())
            if (wealth <= ZERO or abs(wealth + fees - pretrade) > tolerance
                    or abs(sum(trades.values()) + fees - funding) > tolerance):
                raise ArithmeticError("Execution failed cash reconciliation")
            if target is not None and any(abs(holdings[s] - target[s] * wealth) > tolerance for s in symbols):
                raise ArithmeticError("Execution failed post-cost target reconciliation")
            peak = max(peak, wealth)
            ledger.append(ExecutionMark(
                index, decision, marked, trades, holdings, wealth, fees, traded, wealth / peak - ONE,
                commission, spread, slippage, traded / pretrade,
            ))
        return ExecutionResult(
            starting_cash, delay, commission_bps, dict(half_spread_bps), slippage_bps,
            tuple(ledger), tuple(unfilled), sum(m.fees for m in ledger), sum(m.commission for m in ledger),
            sum(m.spread for m in ledger), sum(m.slippage for m in ledger), sum(m.traded for m in ledger),
            sum(m.turnover for m in ledger), min(m.drawdown for m in ledger), ledger[-1].wealth,
        )
