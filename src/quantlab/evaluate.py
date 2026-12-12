"""Deterministic close-to-close evaluation for the registered three portfolios."""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, localcontext
from statistics import median

from quantlab.contracts import (
    DataKind, DecisionSession, EvaluationResult, EvaluationSettings, LedgerRow,
    Portfolio, PortfolioSummary, SessionBar, SourceRow, Stage, ValidatedDataset,
)
from quantlab.signal import trend_decisions

ZERO = Decimal(0)
ONE = Decimal(1)


def evaluate(
    dataset: ValidatedDataset, schedule: Sequence[DecisionSession], settings: EvaluationSettings,
    *, delayed_entry: bool = False, fixture_targets: Mapping[date, str] | None = None,
) -> EvaluationResult:
    if settings.stage not in (Stage.EXPLORATORY, Stage.FROZEN_HISTORICAL):
        raise ValueError("Historical evaluation requires a historical stage")
    if fixture_targets is not None and dataset.manifest.data_kind is not DataKind.SYNTHETIC:
        raise ValueError("Scheduled fixture targets require synthetic inputs")
    bars = {(bar.session, bar.symbol): bar for bar in dataset.bars}
    days = sorted({day for day, _ in bars if settings.first_fill_session <= day <= settings.last_mark_session})
    if not days or days[0] != settings.first_fill_session or days[-1] != settings.last_mark_session:
        raise ValueError("The dataset must cover both scoring endpoints")
    symbols = (settings.signal_symbol, settings.defensive_symbol)
    signals = [decision.signal_session for decision in schedule]
    fills = [decision.fill_session for decision in schedule]
    if not fills or fills[0] != days[int(delayed_entry)] or fills != sorted(set(fills)) or signals != sorted(set(signals)):
        raise ValueError("Expected an ordered schedule starting at the first scoring close")
    for decision in schedule:
        signal_bar = bars.get((decision.signal_session, symbols[0]))
        fill_bar = bars.get((decision.fill_session, symbols[0]))
        if not signal_bar or not fill_bar or not signal_bar.close_utc < decision.cutoff_utc < fill_bar.close_utc:
            raise ValueError("Expected signal close < decision cutoff < fill close")
        if decision.fill_session not in days:
            raise ValueError("Scheduled fill falls outside the scoring window")
    if fixture_targets is not None:
        if set(fixture_targets) != set(fills) or set(fixture_targets.values()) - set(symbols):
            raise ValueError("Fixture targets must cover every scheduled fill using SPY or BIL")

    with localcontext(prec=50):
        decisions = () if fixture_targets is not None else trend_decisions(dataset.bars, schedule, settings)
        targets = fixture_targets if fixture_targets is not None else {
            decision.schedule.fill_session: decision.target_symbol for decision in decisions
        }
        fee = settings.fee_basis_points_per_leg / 10000
        starting_cash = settings.starting_cash_usd
        rows = []
        summaries = []
        warnings = []
        if fixture_targets is None:
            trailing_volume = _trailing_dollar_volume(dataset.bars, schedule, symbols)
        for portfolio in Portfolio:
            balances = (ZERO, ZERO)
            entry_balances = balances
            entry_bars = None
            peak = starting_cash
            max_drawdown = fees = ZERO
            previous = None
            held_symbol = None
            for day in days:
                if day < fills[0]:
                    rows.append(LedgerRow(
                        portfolio, day, ZERO, ZERO, ZERO, ZERO, ZERO,
                        starting_cash, starting_cash, ZERO, ZERO, (),
                    ))
                    continue
                current = tuple(bars[day, symbol] for symbol in symbols)
                wealth_previous = sum(balances) if previous else starting_cash
                earned = tuple(value / wealth_previous for value in balances)
                if entry_bars is not None:
                    # Anchor each sleeve to its last trade to avoid rounding drift during a hold.
                    balances = tuple(
                        value * (bar.adjusted_close / entry.adjusted_close)
                        for value, bar, entry in zip(entry_balances, current, entry_bars, strict=True)
                    )
                pretrade = sum(balances) if previous else starting_cash
                sources: list[SourceRow] = [
                    bar.adjusted_source for pair in (entry_bars, previous, current) if pair for bar in pair
                ] if previous else []
                traded = cost = ZERO
                if portfolio is Portfolio.TREND:
                    target = targets.get(day, held_symbol)
                    if target != held_symbol:
                        index = symbols.index(target)
                        sale = pretrade if previous else ZERO
                        buy = (pretrade - sale * fee) / (ONE + fee)
                        traded = sale + buy
                        cost = traded * fee
                        balances = (buy, ZERO) if index == 0 else (ZERO, buy)
                        sources.append(current[index].raw_source)
                        legs = [(target, buy)]
                        if held_symbol is not None:
                            sources.append(current[symbols.index(held_symbol)].raw_source)
                            legs.append((held_symbol, sale))
                        if fixture_targets is None:
                            warnings.extend(_liquidity_warnings(portfolio, legs, day, trailing_volume))
                        held_symbol = target
                elif previous is None:
                    traded = starting_cash / (ONE + fee)
                    cost = traded * fee
                    weights = (ONE, ZERO) if portfolio is Portfolio.BUY_HOLD_SPY else (
                        settings.passive_spy_weight, settings.passive_bil_weight,
                    )
                    balances = tuple(traded * weight for weight in weights)
                    sources.extend(bar.raw_source for bar, weight in zip(current, weights) if weight)
                    if fixture_targets is None:
                        legs = [(symbol, balance) for symbol, balance in zip(symbols, balances) if balance]
                        warnings.extend(_liquidity_warnings(portfolio, legs, day, trailing_volume))
                if traded:
                    entry_balances = balances
                    entry_bars = current
                wealth = sum(balances)
                after = tuple(value / wealth for value in balances)
                fees += cost
                peak = max(wealth, peak)
                max_drawdown = max(max_drawdown, ONE - wealth / peak)
                rows.append(LedgerRow(
                    portfolio, day, *earned, *after, pretrade / wealth_previous - ONE,
                    pretrade, wealth, traded, cost, tuple(dict.fromkeys(sources)),
                ))
                previous = current
            elapsed = (days[-1] - days[0]).days
            cagr = (wealth / starting_cash) ** (Decimal("365.25") / elapsed) - ONE if elapsed else None
            summaries.append(PortfolioSummary(portfolio, wealth, cagr, max_drawdown, fees))
        return EvaluationResult(
            dataset.manifest.snapshot_sha256, dataset.manifest.data_kind, settings.stage,
            decisions, tuple(rows), tuple(summaries), tuple(warnings),
        )


def _trailing_dollar_volume(
    bars: Sequence[SessionBar], schedule: Sequence[DecisionSession], symbols: tuple[str, str],
) -> dict[tuple[date, str], Decimal]:
    volumes = {}
    for symbol in symbols:
        series = [row for row in bars if row.symbol == symbol]
        positions = {row.session: index for index, row in enumerate(series, 1)}
        for decision in schedule:
            end = positions[decision.signal_session]
            if end < 20:
                raise ValueError(f"Insufficient liquidity history for {symbol} on {decision.signal_session}")
            volumes[decision.fill_session, symbol] = median(
                bar.raw_close * bar.raw_volume_shares for bar in series[end - 20:end]
            )
    return volumes


def _liquidity_warnings(
    portfolio: Portfolio, legs: list[tuple[str, Decimal]], day: date,
    trailing_volume: dict[tuple[date, str], Decimal],
) -> list[str]:
    return [
        f"{day} {portfolio} {symbol} leg exceeds 0.1% of trailing median raw dollar volume"
        for symbol, dollars in legs if dollars > trailing_volume[day, symbol] / 1000
    ]
