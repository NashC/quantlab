"""Fit constrained long-only allocations to an explicit synthetic training window."""

import argparse
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal, InvalidOperation, localcontext

import numpy as np

from quantlab.codec import json_bytes
from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.diversification import analyze_diversification
from quantlab.portfolio import ordered_weights

_GRID = Decimal("1e-14")
_ZERO, _ONE = Decimal(0), Decimal(1)


@dataclass(frozen=True, slots=True)
class Allocation:
    weights: dict[str, Decimal]
    daily_volatility: float
    variance_shares: dict[str, float]
    sample_variance_shares: dict[str, float] | None
    max_share_deviation: float
    iterations: int
    optimality_gap: float | None
    sample_daily_volatility: float
    effective_holdings: float
    at_floor: tuple[str, ...]
    at_cap: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AllocationReport:
    snapshot_sha256: str
    data_kind: DataKind
    symbols: tuple[str, ...]
    first_session: date
    last_session: date
    observations: int
    bounds: dict[str, tuple[Decimal, Decimal]]
    shrinkage: Decimal
    covariance: tuple[tuple[float, ...], ...]
    fitted_condition_number: float
    equal_weight: Allocation
    minimum_variance: Allocation
    risk_parity: Allocation


def _fraction(value):
    return (isinstance(value, Decimal) and value.is_finite() and _ZERO <= value <= _ONE
            and value == value.quantize(Decimal("1e-10")))


def _limits(names, bounds):
    if not isinstance(bounds, Mapping) or not set(bounds) <= set(names):
        raise ValueError("Specify bounds only for included symbols")
    limits = {}
    for name in names:
        pair = bounds.get(name, (_ZERO, _ONE))
        if (not isinstance(pair, tuple) or len(pair) != 2 or not all(map(_fraction, pair))
                or pair[0] > pair[1] or pair[1] == 0):
            raise ValueError("Use (floor, cap) Decimal fractions with positive cap and at most ten places")
        limits[name] = pair
    lo, hi = zip(*limits.values(), strict=True)
    if sum(lo) > 1 or sum(hi) < 1 or (sum(lo) == 1 and 0 in lo):
        raise ValueError("Bounds must permit a fully invested mix with positive risk parity weights")
    return limits


def _control(low, high):
    # Euclidean projection of equal weights. The free weights share one level.
    left, right = 0., 1.
    for _ in range(55):
        mid = (left + right) / 2
        if np.clip(mid, low, high).sum() < 1:
            left = mid
        else:
            right = mid
    return np.clip(right, low, high)


def _mandate(weights, limits):
    """Round to an accounting grid and balance residue within the original bounds."""
    result = {s: max(lo, min(hi, Decimal(str(w)).quantize(_GRID)))
              for (s, (lo, hi)), w in zip(limits.items(), weights, strict=True)}
    residue = _ONE - sum(result.values())
    for s, (lo, hi) in limits.items():
        if not residue:
            break
        change = max(lo - result[s], min(hi - result[s], residue))
        result[s] += change
        residue -= change
    ordered_weights(result)
    return result


def _gradient(cov, w, parity):
    # Gradient of log volatility, minus log geometric mean for risk budgeting.
    marginal = cov @ w
    gradient = marginal / (w @ marginal)
    if parity:
        if np.any(w <= 0):
            raise ArithmeticError("Risk parity needs strictly positive weights")
        gradient -= 1 / (len(w) * w)
    return gradient


def _fit(cov, start, low, high, parity):
    """Transfer mass from the dearest feasible marginal to the cheapest."""
    w = start.copy()
    for iteration in range(20_000):
        gradient = _gradient(cov, w, parity)
        buy = np.argmin(np.where(w < high, gradient, np.inf))
        sell = np.argmax(np.where(w > low, gradient, -np.inf))
        step = min(high[buy] - w[buy], w[sell] - low[sell])
        if step <= 0 or gradient[sell] - gradient[buy] <= 1e-10:
            return w, iteration
        curvature = float(cov[buy, buy] + cov[sell, sell] - 2 * cov[buy, sell])
        slope = float((cov[buy] - cov[sell]) @ w)
        if parity:
            # On this line volatility is convex and the geometric mean is
            # concave and positive. The sign changes at the ratio minimum.
            variance = float(w @ cov @ w)
            incoming, outgoing = float(w[buy]), float(w[sell])
            a, b = 0., float(step)
            for _ in range(52):
                delta = (a + b) / 2
                # Clear the positive denominators in the directional derivative.
                x, y = incoming + delta, outgoing - delta
                v = variance + delta * (2 * slope + delta * curvature)
                if len(w) * x * y * (slope + delta * curvature) < (y - x) * v:
                    a = delta
                else:
                    b = delta
            step = b if b < w[sell] else a
        else:
            step = min(step, -slope / curvature)
        w[buy] = min(high[buy], w[buy] + step)
        w[sell] = max(low[sell], w[sell] - step)
    raise ArithmeticError("Allocation failed to converge")


def _describe(weights, cov, low, high, iterations, parity, sample_cov):
    """Recheck stationarity on the actual Decimal mandate after rounding."""
    w = np.asarray(tuple(weights.values()), dtype=float)
    marginal = cov @ w
    variance = w @ marginal
    shares = w * marginal / variance
    if not np.isfinite(shares).all() or abs(shares.sum() - 1) > 1e-10:
        raise ArithmeticError("Variance shares failed to reconcile")
    gap = None
    if parity is not None:
        g = _gradient(cov, w, parity)
        # Largest linearized improvement over the entire feasible set.
        best = low.copy()
        remaining = max(0., 1 - best.sum())
        for i in np.argsort(g):
            amount = min(remaining, high[i] - low[i])
            best[i] += amount
            remaining -= amount
        gap = float(max(0., g @ (w - best)))
        if gap > 1e-8:
            raise ArithmeticError("Allocation lost optimality after rounding")
    # Compare every fitted mandate on the same unshrunk sample. An exactly
    # hedged portfolio may have zero sample variance after shrinkage enabled a fit.
    sample_variance = float(w @ sample_cov @ w)
    if sample_variance < -1e-12 * np.max(sample_cov.diagonal()):
        raise ArithmeticError("Negative sample variance")
    # A perfect hedge can leave only floating-point cancellation noise. Scale
    # the cutoff by gross variance terms, so a small, stable risk remains usable.
    sample_shares = None
    if sample_variance > 1e-12 * (w @ np.abs(sample_cov) @ w):
        contributions = w * (sample_cov @ w) / sample_variance
        if np.isfinite(contributions).all() and abs(contributions.sum() - 1) <= 1e-10:
            sample_shares = dict(zip(weights, contributions.tolist(), strict=True))
    return Allocation(weights, float(np.sqrt(variance)), dict(zip(weights, shares.tolist(), strict=True)),
                      sample_shares,
                      float(np.max(abs(shares - 1 / len(w)))), iterations, gap,
                      float(np.sqrt(max(0., sample_variance))), float(1 / (w @ w)),
                      tuple(s for i, s in enumerate(weights) if w[i] == low[i]),
                      tuple(s for i, s in enumerate(weights) if w[i] == high[i]))


def construct_allocations(
    dataset: ValidatedDataset,
    symbols: Sequence[str],
    *,
    first_session: date,
    last_session: date,
    bounds: Mapping[str, tuple[Decimal, Decimal]] | None = None,
    shrinkage: Decimal = Decimal("0.1"),
) -> AllocationReport:
    """Estimate three targets without simulating their performance or reading an archive."""
    if (not isinstance(symbols, Sequence) or isinstance(symbols, str) or len(symbols) < 2
            or any(not isinstance(s, str) or not s.strip() for s in symbols)
            or len(set(symbols)) != len(symbols)):
        raise ValueError("Select at least two unique symbols")
    if type(first_session) is not date or type(last_session) is not date or first_session >= last_session:
        raise ValueError("Supply distinct ordered training session dates")
    names = tuple(sorted(symbols))
    return _fit_covariance(dataset, names, first_session, last_session, bounds, shrinkage)


def _fit_covariance(dataset, names, first_session, last_session, bounds, shrinkage, *,
                    moments: tuple[int, np.ndarray] | None = None) -> AllocationReport:
    """Reuse unshrunk moments across settings on the same validated training window."""
    with localcontext(Context(prec=50)), np.errstate(all="raise"):
        if not _fraction(shrinkage):
            raise ValueError("Use a Decimal shrinkage fraction with at most ten places")
        limits = _limits(names, {} if bounds is None else bounds)
        low, high = np.array(tuple(limits.values()), dtype=float).T
        control = _mandate(_control(low, high), limits)
        if moments is None:
            sample = analyze_diversification(
                dataset, control, benchmark=names[0], first_session=first_session, last_session=last_session,
                window=(last_session - first_session).days + 1,
            ).full
            observations, sample_cov = sample.observations, np.array(sample.covariance)
        else:
            observations, sample_cov = moments
        if observations <= len(names):
            raise ValueError("Training needs more return observations than assets")
        cov = sample_cov.copy()
        off_diagonal = ~np.eye(len(names), dtype=bool)
        cov[off_diagonal] *= 1 - float(shrinkage)
        values = np.linalg.eigvalsh(cov)
        if values[0] <= 1e-12 * values[-1]:
            raise ValueError("Singular or unstable covariance. Check constant assets or increase shrinkage")
        start = np.asarray(tuple(control.values()), dtype=float)

        def solve(parity):
            weights, steps = _fit(cov / values[-1], start, low, high, parity)
            return _describe(_mandate(weights, limits), cov, low, high, steps, parity, sample_cov)

        return AllocationReport(
            dataset.manifest.snapshot_sha256, dataset.manifest.data_kind, names, first_session,
            last_session, observations, limits, shrinkage, tuple(map(tuple, cov.tolist())),
            float(values[-1] / values[0]),
            _describe(control, cov, low, high, 0, None, sample_cov), solve(False), solve(True),
        )


def main():
    from quantlab.dashboard.builder import LOADINGS, synthetic_dataset

    def fraction(text):
        try:
            return Decimal(text)
        except InvalidOperation as exc:
            raise argparse.ArgumentTypeError("Expected a decimal fraction") from exc

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["demo"])
    parser.add_argument("--symbols", nargs="+", choices=sorted(LOADINGS), default=["SPY", "BIL", "IEF"])
    parser.add_argument("--cap", type=fraction, default=Decimal("0.60"))
    parser.add_argument("--shrinkage", type=fraction, default=Decimal("0.10"))
    args = parser.parse_args()
    try:
        report = construct_allocations(
            synthetic_dataset(), args.symbols, first_session=date(2022, 1, 3), last_session=date(2023, 12, 29),
            bounds=dict.fromkeys(args.symbols, (_ZERO, args.cap)), shrinkage=args.shrinkage,
        )
    except (ValueError, ArithmeticError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(json_bytes(report))


if __name__ == "__main__":
    main()
