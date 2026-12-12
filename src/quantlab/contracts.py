"""Version 1 of the interfaces shared by import, evaluation, and reporting."""

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum

SCHEMA_VERSION = 1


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
class EvaluationSettings:
    experiment: str
    stage: Stage
    first_mark: date
    last_mark: date
    lookback_sessions: int
    starting_cash_usd: Decimal
    fee_basis_points_per_leg: Decimal
    decision_timezone: str
    decision_time: time
    passive_spy_weight: Decimal
    passive_bil_weight: Decimal


@dataclass(frozen=True, slots=True)
class LedgerRow:
    portfolio: Portfolio
    session: date
    spy_weight_before_fill: Decimal
    bil_weight_before_fill: Decimal
    spy_weight_after_fill: Decimal
    bil_weight_after_fill: Decimal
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
    ledger: tuple[LedgerRow, ...]
    summaries: tuple[PortfolioSummary, ...]
    warnings: tuple[str, ...] = ()
