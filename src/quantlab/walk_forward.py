"""Chronological refits and matched allocation sensitivities on invented closes."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from itertools import pairwise, product

import numpy as np

from quantlab.allocation import _fit_covariance
from quantlab.contracts import ValidatedDataset
from quantlab.diversification import _covariance
from quantlab.portfolio import aligned_bars

_SYMBOLS = ("BIL", "IEF", "SPY")  # Covariance and optimizer must share sorted columns.
_CAPS = (Decimal(".4"), Decimal(".6"), Decimal(1))
_SHRINKAGES = (Decimal(0), Decimal(".5"), Decimal(1))
_CAP, _SHRINKAGE = Decimal(".6"), Decimal(".5")
type Weights = dict[str, Decimal]


@dataclass(frozen=True, slots=True)
class Fold:
    """Targets apply to returns[start:stop], between closes entry and through."""

    first_session: date
    decision: date
    entry: date
    through: date
    start: int
    stop: int
    weights: Weights
    minimum_variance: Weights
    equal_weight: Weights


@dataclass(frozen=True, slots=True)
class Stability:
    """Half-L1 changes in targets, excluding market drift and execution costs."""

    lookback: int
    cap: Decimal
    shrinkage: Decimal
    weights: tuple[Weights, ...]
    distances: tuple[Decimal, ...]
    mean_distance: Decimal
    max_distance: Decimal
    mean_turnover: Decimal
    low: Weights
    high: Weights
    latest: Weights


@dataclass(frozen=True, slots=True)
class WalkForward:
    snapshot_sha256: str
    lookback: int
    hold: int
    cap: Decimal
    shrinkage: Decimal
    sessions: tuple[date, ...]
    returns: tuple[dict[str, Decimal], ...]
    folds: tuple[Fold, ...]
    stability: tuple[Stability, ...]
    minimum_stability: tuple[Stability, ...]

    @property
    def targets(self):
        return {fold.start: fold.weights for fold in self.folds}

    @property
    def minimum_targets(self):
        return {fold.start: fold.minimum_variance for fold in self.folds}

    @property
    def equal_targets(self):
        return {fold.start: fold.equal_weight for fold in self.folds}


def _distance(a, b):
    return sum(abs(a[s] - b[s]) for s in _SYMBOLS) / 2


def _stability(settings, weights, baseline):
    distances = tuple(_distance(w, ref) for w, ref in zip(weights, baseline, strict=True))
    turnover = sum(_distance(a, b) for a, b in pairwise(weights))
    return Stability(
        *settings, tuple(weights), distances, sum(distances) / len(weights), max(distances),
        turnover / (len(weights) - 1),
        {s: min(w[s] for w in weights) for s in _SYMBOLS},
        {s: max(w[s] for w in weights) for s in _SYMBOLS}, weights[-1],
    )


def _check_timing(rows):
    cutoff = rows[-1][0].close_utc
    for row in rows:
        for bar in row:
            stamps = (bar.first_seen_at_utc, bar.retrieved_at_utc)
            if bar.published_at_utc is not None:
                stamps += (bar.published_at_utc,)
            if any(not isinstance(t, datetime) or t.utcoffset() is None or t > cutoff for t in stamps):
                raise ValueError(f"Training bar unavailable at decision for {bar.symbol} on {bar.session}")


def _window_fits(dataset, dates, changes, decision, lookbacks):
    for n in lookbacks:
        # changes[i] ends at dates[i+1]. Exclude the move into the fill.
        training = np.asarray(changes[decision - n:decision], dtype=object)
        moments = len(training), _covariance(training)
        for cap, shrink in product(_CAPS, _SHRINKAGES):
            fit = _fit_covariance(
                dataset, _SYMBOLS, dates[decision - n], dates[decision],
                dict.fromkeys(_SYMBOLS, (Decimal(0), cap)), shrink, moments=moments,
            )
            yield (n, cap, shrink), fit


def walk_forward(
    dataset: ValidatedDataset, *, lookbacks: tuple[int, ...] = (126, 252), hold: int = 63,
) -> WalkForward:
    """Plan one continuous test path. Use execute(plan.returns, plan.targets) for the ledger.

    The longest lookback defines the first decision and the reference mandate.
    Every setting refits on the same dates. Decisions use information through the
    decision close and fill at the next close before any returns on the new mix.
    Execution delay, if supplied to execute, is additional to this one-close lag.
    """
    if (not isinstance(lookbacks, tuple) or not lookbacks
            or any(type(n) is not int or n <= len(_SYMBOLS) for n in lookbacks)
            or len(set(lookbacks)) != len(lookbacks)):
        raise ValueError("Use distinct integer lookbacks with more returns than assets")
    if type(hold) is not int or hold < 1:
        raise ValueError("Hold length must be a positive integer session count")
    rows = aligned_bars(dataset, _SYMBOLS)
    windows = sorted(lookbacks)
    longest = windows[-1]
    entry = longest + 1
    if len(rows) - entry - 1 <= hold:
        raise ValueError("Need a full training window, next-close entry and at least two holding windows")
    dates = tuple(row[0].session for row in rows)
    sessions = dates[entry:]
    folds = []
    grid = {key: [] for key in product(windows, _CAPS, _SHRINKAGES)}
    minimum = {key: [] for key in grid}
    with localcontext(Context(prec=50)), np.errstate(all="raise"):
        changes = tuple(tuple((b.adjusted_close - a.adjusted_close) / a.adjusted_close
                              for a, b in zip(prev, curr, strict=True)) for prev, curr in pairwise(rows))
        for start in range(0, len(sessions) - 1, hold):
            stop = min(start + hold, len(sessions) - 1)
            decision = entry + start - 1
            _check_timing(rows[decision - longest:decision + 1])
            fits = dict(_window_fits(dataset, dates, changes, decision, windows))
            for key, fit in fits.items():
                grid[key].append(fit.risk_parity.weights)
                minimum[key].append(fit.minimum_variance.weights)
            ref = fits[longest, _CAP, _SHRINKAGE]
            folds.append(Fold(ref.first_session, ref.last_session, sessions[start], sessions[stop],
                              start, stop, ref.risk_parity.weights, ref.minimum_variance.weights,
                              ref.equal_weight.weights))

        def sensitivity(cases):
            baseline = cases[longest, _CAP, _SHRINKAGE]
            return tuple(_stability(key, weights, baseline) for key, weights in cases.items())

        returns = tuple(dict(zip(_SYMBOLS, r, strict=True)) for r in changes[entry:])
        return WalkForward(dataset.manifest.snapshot_sha256, longest, hold, _CAP, _SHRINKAGE,
                           sessions, returns, tuple(folds), sensitivity(grid), sensitivity(minimum))
