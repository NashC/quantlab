"""Exploratory cross-asset risk estimates for complete synthetic XNYS panels."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal, localcontext

import numpy as np

from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.portfolio import aligned_bars, ordered_weights


@dataclass(frozen=True, slots=True)
class RiskSample:
    """Per-session sample moments in report symbol order. None denotes undefined."""

    observations: int
    covariance: tuple[tuple[float, ...], ...] | None = None
    correlation: tuple[tuple[float | None, ...], ...] | None = None
    asset_volatility: tuple[float, ...] | None = None
    portfolio_volatility: float | None = None
    diversification_ratio: float | None = None
    variance_shares: tuple[float, ...] | None = None


@dataclass(frozen=True, slots=True)
class RiskWindow:
    base_close: date
    end_close: date
    risk: RiskSample


@dataclass(frozen=True, slots=True)
class DiversificationReport:
    snapshot_sha256: str
    data_kind: DataKind
    symbols: tuple[str, ...]
    weights: tuple[Decimal, ...]
    sessions: tuple[date, ...]
    benchmark: str
    stress_drawdown: Decimal
    stress_end_sessions: tuple[date, ...]
    window: int
    full: RiskSample
    stress: RiskSample
    ordinary: RiskSample
    rolling: tuple[RiskWindow, ...]


def _covariance(returns: np.ndarray) -> np.ndarray:
    """Sample covariance of at least two Decimal rows, in current column order."""
    # Subtract the sample's first row in Decimal before conversion. Converting
    # levels first can erase the variation in nearly constant return series.
    offsets = returns - returns[0]
    centered = np.asarray(offsets, dtype=np.float64)
    if not np.isfinite(centered).all() or np.any((centered == 0) & offsets.astype(bool)):
        raise ValueError("Return differences exceed the supported numeric range")
    centered -= centered.mean(axis=0)
    cov = np.einsum("ti,tj->ij", centered, centered) / (len(returns) - 1)
    if not np.isfinite(cov).all() or np.any((cov.diagonal() == 0) & centered.any(axis=0)):
        raise ValueError("Covariance exceeds the supported numeric range")
    return cov


def _sample(returns: np.ndarray, weights: np.ndarray) -> RiskSample:
    n = len(returns)
    if n < 2:
        return RiskSample(n)

    cov = _covariance(returns)
    sigma = np.sqrt(cov.diagonal())
    scale = np.outer(sigma[:-1], sigma[:-1])
    corr = np.divide(cov[:-1, :-1], scale, out=np.zeros_like(scale), where=scale > 0)
    np.fill_diagonal(corr, 1.0)
    corr = np.clip(corr, -1.0, 1.0)
    correlations = tuple(
        tuple(float(r) if valid else None for r, valid in zip(row, mask, strict=True))
        for row, mask in zip(corr, scale > 0, strict=True)
    )

    ratio = shares = None
    if sigma[-1] > 0:
        ratio = float(np.sum(weights * sigma[:-1]) / sigma[-1])
        shares = tuple((weights * cov[:-1, -1] / cov[-1, -1]).tolist())
        if not np.isclose(sum(shares), 1.0, rtol=0, atol=1e-10):
            raise ValueError("Variance contributions failed to reconcile")
    return RiskSample(
        observations=n,
        covariance=tuple(map(tuple, cov[:-1, :-1].tolist())),
        correlation=correlations,
        asset_volatility=tuple(sigma[:-1].tolist()),
        portfolio_volatility=float(sigma[-1]),
        diversification_ratio=ratio,
        variance_shares=shares,
    )


def analyze_diversification(
    dataset: ValidatedDataset,
    weights: Mapping[str, Decimal],
    *,
    benchmark: str,
    window: int = 63,
    stress_drawdown: Decimal = Decimal("0.10"),
    first_session: date | None = None,
    last_session: date | None = None,
) -> DiversificationReport:
    """Describe a frictionless constant-weight mix. Stress is known at interval start."""
    if type(window) is not int or window < 2:
        raise ValueError("A window needs at least two returns")
    if not (isinstance(stress_drawdown, Decimal) and stress_drawdown.is_finite()
            and 0 < stress_drawdown < 1):
        raise ValueError("Stress drawdown must be a Decimal strictly between zero and one")
    symbols, target = ordered_weights(weights)
    if len(symbols) < 2 or benchmark not in symbols:
        raise ValueError("Select at least two symbols including the benchmark")
    rows = aligned_bars(dataset, symbols, first_session=first_session, last_session=last_session)
    if len(rows) < 2:
        raise ValueError("At least two closes are required")
    sessions = tuple(row[0].session for row in rows)
    index = symbols.index(benchmark)
    peak = rows[0][index].adjusted_close
    stress = []
    returns = []
    with localcontext(Context(prec=50)):
        for prior, current in zip(rows, rows[1:]):
            price = prior[index].adjusted_close
            peak = max(peak, price)
            stress.append(peak - price >= stress_drawdown * peak)
            changes = tuple((b.adjusted_close - a.adjusted_close) / a.adjusted_close
                            for a, b in zip(prior, current, strict=True))
            portfolio = sum(w * r for w, r in zip(target, changes, strict=True))
            returns.append((*changes, portfolio))
    values = np.asarray(returns, dtype=object)
    allocation = np.asarray(target, dtype=np.float64)
    if any(w and not f for w, f in zip(target, allocation, strict=True)):
        raise ValueError("Weights exceed the supported numeric range")
    mask = np.asarray(stress)
    stress_days = tuple(day for day, flag in zip(sessions[1:], stress, strict=True) if flag)
    try:
        with localcontext(Context(prec=50)), np.errstate(all="raise"):
            rolling = tuple(
                RiskWindow(sessions[i - window], sessions[i], _sample(values[i - window:i], allocation))
                for i in range(window, len(sessions))
            )
            return DiversificationReport(
                dataset.manifest.snapshot_sha256, dataset.manifest.data_kind, symbols, target, sessions,
                benchmark, stress_drawdown, stress_days,
                window, _sample(values, allocation), _sample(values[mask], allocation),
                _sample(values[~mask], allocation), rolling,
            )
    except FloatingPointError as exc:
        raise ValueError("Risk estimates exceed the supported numeric range") from exc
