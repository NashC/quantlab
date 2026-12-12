"""Interfaces shared by import, evaluation, and reporting."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

SCHEMA_VERSION = 2


class DataKind(StrEnum):
    SYNTHETIC = "synthetic"
    MARKET = "market"


class Stage(StrEnum):
    EXPLORATORY = "exploratory"
    FROZEN_HISTORICAL = "frozen_historical"
    PROSPECTIVE_PAPER = "prospective_paper"


class Portfolio(StrEnum):
    TREND = "trend"
    BUY_HOLD_SPY = "buy_hold_spy"
    BUY_HOLD_80_20 = "buy_hold_80_20"


@dataclass(frozen=True, slots=True)
class SourceRow:
    sha256: str
    row_number: int


@dataclass(frozen=True, slots=True)
class SessionBar:
    symbol: str
    session: date
    close_utc: datetime
    raw_open: Decimal
    raw_high: Decimal
    raw_low: Decimal
    raw_close: Decimal
    raw_volume_shares: Decimal
    adjusted_close: Decimal
    raw_source: SourceRow
    adjusted_source: SourceRow
    retrieved_at_utc: datetime
    first_seen_at_utc: datetime
    published_at_utc: datetime | None = None


@dataclass(frozen=True, slots=True)
class SnapshotManifest:
    snapshot_sha256: str
    schema_version: int
    data_kind: DataKind
    provider: str
    calendar: str
    calendar_version: str
    source_sha256: tuple[str, ...]
    normalized_sha256: str


@dataclass(frozen=True, slots=True)
class ValidatedDataset:
    manifest: SnapshotManifest
    bars: tuple[SessionBar, ...]


@dataclass(frozen=True, slots=True)
class DecisionSession:
    signal_session: date
    cutoff_utc: datetime
    fill_session: date


@dataclass(frozen=True, slots=True)
class SignalDecision:
    schedule: DecisionSession
    signal_adjusted_close: Decimal
    trailing_mean: Decimal
    target_symbol: str
    signal_sources: tuple[SourceRow, ...]


@dataclass(frozen=True, slots=True)
class EvaluationSettings:
    experiment: str
    stage: Stage
    first_fill_session: date
    last_mark_session: date
    signal_symbol: str
    defensive_symbol: str
    lookback_sessions: int
    starting_cash_usd: Decimal
    fee_basis_points_per_leg: Decimal
    passive_spy_weight: Decimal
    passive_bil_weight: Decimal


@dataclass(frozen=True, slots=True)
class LedgerRow:
    portfolio: Portfolio
    session: date
    spy_weight_for_interval: Decimal
    bil_weight_for_interval: Decimal
    spy_weight_after_close: Decimal
    bil_weight_after_close: Decimal
    gross_interval_return: Decimal
    wealth_before_fees_usd: Decimal
    wealth_after_fees_usd: Decimal
    traded_usd: Decimal
    fees_usd: Decimal
    source_rows: tuple[SourceRow, ...]


@dataclass(frozen=True, slots=True)
class PortfolioSummary:
    portfolio: Portfolio
    ending_wealth_usd: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    fees_usd: Decimal


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    snapshot_sha256: str
    data_kind: DataKind
    stage: Stage
    decisions: tuple[SignalDecision, ...]
    ledger: tuple[LedgerRow, ...]
    summaries: tuple[PortfolioSummary, ...]
    warnings: tuple[str, ...] = ()
