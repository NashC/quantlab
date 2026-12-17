"""Shared portfolio accounting and synthetic exploration. See PORTFOLIO.md."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Context, Decimal, Inexact, localcontext
from enum import StrEnum
from importlib.metadata import version
from re import fullmatch

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import SCHEMA_VERSION, DataKind, SessionBar, SourceRow, ValidatedDataset
from quantlab.validate import validate_bar, validate_coverage

ZERO, ONE = Decimal(0), Decimal(1)
_TOLERANCE = Decimal("1e-45")


class Rebalance(StrEnum):
    BUY_AND_HOLD = "buy_and_hold"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"


@dataclass(frozen=True, slots=True)
class Sleeve:
    symbol: str
    weight_for_interval: Decimal
    marked_usd: Decimal
    trade_usd: Decimal  # Signed, before fees. Positive means buy.
    after_usd: Decimal
    weight_after_close: Decimal
    adjusted_close: Decimal
    raw_close: Decimal
    adjusted_source: SourceRow
    raw_source: SourceRow


@dataclass(frozen=True, slots=True)
class PortfolioMark:
    session: date
    close_utc: datetime
    action: str
    sleeves: tuple[Sleeve, ...]
    gross_interval_return: Decimal
    net_interval_return: Decimal
    wealth_before_fees_usd: Decimal
    wealth_after_fees_usd: Decimal
    traded_usd: Decimal
    turnover: Decimal
    fees_usd: Decimal
    drawdown: Decimal


@dataclass(frozen=True, slots=True)
class PortfolioResult:
    snapshot_sha256: str
    data_kind: DataKind
    frequency: Rebalance
    starting_cash_usd: Decimal
    fee_basis_points_per_leg: Decimal
    target_weights: tuple[tuple[str, Decimal], ...]
    ledger: tuple[PortfolioMark, ...]
    ending_wealth_usd: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    fees_usd: Decimal
    turnover: Decimal


def _check_symbols(symbols: Sequence[str]) -> None:
    if (not symbols or isinstance(symbols, str)
            or any(not isinstance(s, str) or not s or s != s.strip() for s in symbols)
            or len(set(symbols)) != len(symbols)):
        raise ValueError("Expected unique nonempty symbols")


def _finite(value: Decimal) -> bool:
    return isinstance(value, Decimal) and value.is_finite()


def ordered_weights(weights: Mapping[str, Decimal]) -> tuple[tuple[str, ...], tuple[Decimal, ...]]:
    """Validate the entire mandate without normalizing or dropping zero weights."""
    if not isinstance(weights, Mapping):
        raise ValueError("Expected a mapping of symbols to weights")
    _check_symbols(tuple(weights))
    symbols = tuple(sorted(weights))
    target = tuple(weights[s] for s in symbols)
    if any(not _finite(w) or not ZERO <= w <= ONE for w in target):
        raise ValueError("Expected finite Decimal weights in [0, 1]")
    with localcontext(Context(prec=50)) as ctx:
        ctx.traps[Inexact] = True
        try:
            if sum(target) != ONE:
                raise ValueError("Weights must sum to exactly one")
        except Inexact as exc:
            raise ValueError("Weights exceed accounting precision") from exc
    return symbols, target


def aligned_bars(
    dataset: ValidatedDataset, symbols: Sequence[str], *,
    first_session: date | None = None, last_session: date | None = None,
) -> tuple[tuple[SessionBar, ...], ...]:
    """Return a complete XNYS panel ordered by session, then by requested symbol."""
    if dataset.manifest.data_kind is not DataKind.SYNTHETIC:
        raise ValueError("Only synthetic inputs are eligible for this research tool")
    return _aligned_bars(dataset, symbols, first_session, last_session)


def _aligned_bars(dataset, symbols, first_session, last_session):
    _check_symbols(symbols)
    manifest = dataset.manifest
    if manifest.schema_version != SCHEMA_VERSION or manifest.calendar != "XNYS":
        raise ValueError("Expected current-schema XNYS data")
    if manifest.calendar_version != version("exchange-calendars"):
        raise ValueError("Snapshot calendar version differs from the installed calendar")
    if not manifest.source_sha256 or any(
        not isinstance(key, str) or not fullmatch("[a-f0-9]{64}", key)
        for key in (manifest.snapshot_sha256, *manifest.source_sha256)
    ):
        raise ValueError("Expected SHA-256 identities for snapshot and sources")
    if digest(json_bytes(dataset.bars)) != manifest.normalized_sha256:
        raise ValueError("Session bars differ from the validated snapshot")
    bars = tuple(bar for bar in dataset.bars if bar.symbol in symbols)
    if not bars or any(type(bar.session) is not date for bar in bars):
        raise ValueError("Expected dated bars for the selected symbols")
    start = min(bar.session for bar in bars) if first_session is None else first_session
    end = max(bar.session for bar in bars) if last_session is None else last_session
    if type(start) is not date or type(end) is not date or start > end:
        raise ValueError("Expected an ordered session window")
    calendar = xnys(start, end)
    if not calendar.is_session(start) or not calendar.is_session(end):
        raise ValueError("Both endpoints must be XNYS sessions")
    selected = tuple(bar for bar in bars if start <= bar.session <= end)
    validate_coverage(selected, calendar, dict.fromkeys(symbols, start), end)
    by_key = {(bar.session, bar.symbol): bar for bar in selected}
    rows = []
    for day in calendar.sessions_in_range(start, end):
        close = calendar.session_close(day)
        row = tuple(by_key[day.date(), symbol] for symbol in symbols)
        for bar in row:
            for source in (bar.raw_source, bar.adjusted_source):
                if (not isinstance(source, SourceRow) or source.sha256 not in manifest.source_sha256
                        or type(source.row_number) is not int or source.row_number < 1):
                    raise ValueError("Bar does not identify a valid row in a declared source")
            if bar.close_utc != close:
                raise ValueError(f"Incorrect XNYS close for {bar.symbol} on {bar.session}")
            if not all(_finite(value) for value in (
                bar.raw_open, bar.raw_low, bar.raw_high, bar.raw_close,
                bar.adjusted_close, bar.raw_volume_shares,
            )):
                raise ValueError("Expected finite Decimal prices and volumes")
            validate_bar(bar, fractional=True)
        rows.append(row)
    return tuple(rows)


def _period(session: date, frequency: Rebalance) -> tuple[int, int] | None:
    if frequency is Rebalance.BUY_AND_HOLD:
        return None
    months = {Rebalance.MONTHLY: 1, Rebalance.QUARTERLY: 3, Rebalance.ANNUAL: 12}
    return session.year, (session.month - 1) // months[frequency]


def _rebalance(
    marked: tuple[Decimal, ...], target: tuple[Decimal, ...], rate: Decimal,
) -> tuple[Decimal, ...]:
    # Solve x + rate * sum(abs(x * w_i - marked_i)) = wealth. Each step
    # removes any buys that become sales after fees reduce investable wealth.
    wealth = sum(marked)
    if all(abs(w * wealth - value) <= wealth * _TOLERANCE
           for w, value in zip(target, marked, strict=True)):
        return marked
    buys = {i for i, value in enumerate(marked) if target[i] * wealth > value}
    while True:
        base = ONE - rate
        invested = (base * wealth + 2 * rate * sum(marked[i] for i in buys)) / (
            base + 2 * rate * sum(target[i] for i in buys)
        )
        after = tuple(w * invested for w in target)
        removed = {i for i in buys if after[i] <= marked[i]}
        if not removed:
            return after
        buys -= removed


def simulate_portfolio(
    dataset: ValidatedDataset, weights: Mapping[str, Decimal], *,
    frequency: Rebalance = Rebalance.BUY_AND_HOLD,
    starting_cash_usd: Decimal = Decimal("10000"),
    fee_basis_points_per_leg: Decimal = Decimal("5"),
    first_session: date | None = None, last_session: date | None = None,
) -> PortfolioResult:
    """Enter at the first close, then optionally reset at the first close of each period."""
    if not isinstance(frequency, Rebalance):
        raise ValueError("Expected a Rebalance frequency")
    if not _finite(starting_cash_usd) or starting_cash_usd <= ZERO:
        raise ValueError("Expected positive finite Decimal starting cash")
    if not _finite(fee_basis_points_per_leg) or not ZERO <= fee_basis_points_per_leg < 10000:
        raise ValueError("Expected Decimal basis points per leg in [0, 10000)")
    symbols, target = ordered_weights(weights)
    panel = aligned_bars(dataset, symbols, first_session=first_session, last_session=last_session)
    return _account(dataset.manifest, panel, symbols, target, frequency, starting_cash_usd, fee_basis_points_per_leg)


def _account(manifest, panel, symbols, target, frequency, starting_cash_usd, fee_basis_points_per_leg):
    """Apply a validated mandate to a complete panel in the same symbol order."""
    ledger, cagr = _account_marks(panel, symbols, target, frequency, starting_cash_usd, fee_basis_points_per_leg)
    with localcontext(Context(prec=50)):
        return PortfolioResult(
            manifest.snapshot_sha256, manifest.data_kind, frequency,
            starting_cash_usd, fee_basis_points_per_leg, tuple(zip(symbols, target, strict=True)),
            ledger, ledger[-1].wealth_after_fees_usd, cagr, max(mark.drawdown for mark in ledger),
            sum(mark.fees_usd for mark in ledger), sum(mark.turnover for mark in ledger),
        )


def _account_marks(panel, symbols, target, frequency, starting_cash_usd, fee_basis_points_per_leg,
                   *, fill_targets=None):
    """Shared arithmetic only. Callers validate the panel, mandate and data eligibility."""

    with localcontext(Context(prec=50)):
        rate = fee_basis_points_per_leg / 10000
        if rate >= ONE or rate * 10000 != fee_basis_points_per_leg:
            raise ValueError("Fee rate exceeds accounting precision")
        ledger = []
        wealth = peak = starting_cash_usd
        balances = (ZERO,) * len(symbols)
        anchor = panel[0]
        anchor_values = balances
        for index, row in enumerate(panel):
            session = row[0].session
            previous = wealth
            earned = tuple(value / previous for value in balances)
            if index == 0:
                action = "entry"
                marked = balances
                pretrade = starting_cash_usd
                invested = pretrade / (ONE + rate)
                balances = tuple(w * invested for w in target)
            else:
                # Hold each sleeve relative to its last fill to avoid daily rounding drift.
                marked = tuple(
                    amount * (current.adjusted_close / start.adjusted_close)
                    for amount, current, start in zip(anchor_values, row, anchor, strict=True)
                )
                pretrade = sum(marked)
                reset = _period(session, frequency) != _period(ledger[-1].session, frequency)
                if fill_targets is not None:
                    reset = session in fill_targets
                    if reset:
                        target = fill_targets[session]
                if reset:
                    action = "rebalance"
                    balances = _rebalance(marked, target, rate)
                else:
                    action = "hold"
                    balances = marked
            trades = tuple(value - before for value, before in zip(balances, marked, strict=True))
            traded = sum(abs(trade) for trade in trades)
            if traded:
                anchor, anchor_values = row, balances
            fees = rate * traded
            wealth = sum(balances)
            funding = starting_cash_usd if index == 0 else ZERO
            tolerance = pretrade * _TOLERANCE
            if (wealth <= ZERO or abs(pretrade - fees - wealth) > tolerance
                    or abs(sum(trades) + fees - funding) > tolerance):
                raise ArithmeticError("Portfolio failed cash reconciliation")
            if action != "hold" and any(abs(w * wealth - value) > tolerance
                                        for w, value in zip(target, balances, strict=True)):
                raise ArithmeticError("Portfolio failed post-fee allocation reconciliation")
            peak = max(peak, wealth)
            sleeves = tuple(
                Sleeve(bar.symbol, earned[i], marked[i], trades[i], balances[i], balances[i] / wealth,
                       bar.adjusted_close, bar.raw_close, bar.adjusted_source, bar.raw_source)
                for i, bar in enumerate(row)
            )
            ledger.append(PortfolioMark(
                session, row[0].close_utc, action, sleeves,
                pretrade / previous - ONE, wealth / previous - ONE,
                pretrade, wealth, traded, traded / pretrade, fees, ONE - wealth / peak,
            ))
        days = (ledger[-1].session - ledger[0].session).days
        cagr = (wealth / starting_cash_usd) ** (Decimal("365.25") / days) - ONE if days else None
        return tuple(ledger), cagr
