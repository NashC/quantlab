"""Compare fresh walk-forward fits to frozen schedules on paired synthetic paths."""

import argparse
from decimal import Context, Decimal, localcontext
from itertools import pairwise

import numpy as np

from quantlab.allocation import _fit_covariance
from quantlab.codec import digest, json_bytes
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.diversification import _covariance
from quantlab.execution import execute
from quantlab.portfolio import aligned_bars
from quantlab.stress_settings import CASH, COSTS, PASSIVE
from quantlab.walk_forward import _SYMBOLS, _distance, walk_forward

_METHODS = ("parity", "minimum")
_CONTROLS = ("equal", "passive")


def _changes(data):
    rows = aligned_bars(data, _SYMBOLS)
    return np.array([[(b.adjusted_close - a.adjusted_close) / a.adjusted_close
                      for a, b in zip(before, after, strict=True)]
                     for before, after in pairwise(rows)], dtype=object)


def _indices(starts, block, size):
    """One row index per close-to-close move, shared by all three ETFs."""
    return ((starts[:, None] + np.arange(block)) % size).ravel()[:size]


def _refit(data, plan, changes):
    schedules = {name: {} for name in _METHODS}
    limits = dict.fromkeys(_SYMBOLS, (Decimal(0), plan.cap))
    for fold in plan.folds:
        # Position 0 ends at close 1. The next return after this training
        # slice ends at the scheduled fill and is excluded from this fit.
        train = changes[fold.start:fold.start + plan.lookback]
        fit = _fit_covariance(data, _SYMBOLS, fold.first_session, fold.decision,
                              limits, plan.shrinkage, moments=(len(train), _covariance(train)))
        schedules["parity"][fold.start] = fit.risk_parity.weights
        schedules["minimum"][fold.start] = fit.minimum_variance.weights
    returns = tuple(dict(zip(_SYMBOLS, row, strict=True)) for row in changes[plan.lookback + 1:])
    if len(returns) != len(plan.returns):
        raise ValueError("Missing training or test returns")
    return schedules, returns


def _metrics(returns, schedule, cost, delay):
    path = execute(returns, schedule, starting_cash=CASH, delay=delay, **COSTS[cost])
    if path.unfilled or path.ledger[-1].decision is not None:
        raise ValueError("Every order must fill before the last close")
    # Use the pre-trade boundaries of P7.3. Entry costs enter the first return.
    bases = [CASH, *(sum(mark.marked.values()) for mark in path.ledger[1:])]
    daily = sum(b / a - 1 for a, b in pairwise(bases)) / len(returns)
    return daily, path.ending_wealth / CASH - 1, path.max_drawdown


def _summary(values):
    lo, mid, hi = np.quantile(values, [.05, .50, .95], method="linear").tolist()
    return dict(p05=lo, median=mid, p95=hi)


def _compare(results, method, other):
    # The engine reports a negative drawdown. A positive gap is a smaller loss.
    daily, terminal, cushion = zip(*(tuple(float(a-b) for a, b in zip(row[method], row[other], strict=True))
                                     for row in results))
    return dict(mean_daily_excess=_summary(daily), net_return_gap=_summary(terminal),
                drawdown_cushion=_summary(cushion), positive_net_gaps=sum(x > 0 for x in terminal),
                smaller_losses=sum(y > 0 for y in cushion),
                higher_return_and_smaller_loss=sum(x > 0 and y > 0 for x, y in zip(terminal, cushion)))


def _report(plan, starts, distances, results, original, n, draws, block, seed, cost, delay):
    trials = {}
    for method in _METHODS:
        frozen = method + "_frozen"
        comparisons = {}
        for control in _CONTROLS:
            comparisons[control] = dict(
                observed_mean_daily_excess=float(original[method][0] - original[control][0]),
                observed_drawdown_cushion=float(original[method][2] - original[control][2]),
                observed_net_return_gap=float(original[method][1] - original[control][1]),
                refit=_compare(results, method, control), frozen=_compare(results, frozen, control))
        trials[method] = dict(mean_target_distance=_summary(distances[method]),
                              refit_minus_frozen=_compare(results, method, frozen),
                              benchmarks=comparisons)
    return dict(schema=2, purpose="synthetic_walk_refit_dispersion", research_authorized=False,
                snapshot_sha256=plan.snapshot_sha256, starts_sha256=digest(starts.astype("<u8", copy=False).tobytes()),
                draws=draws, block=block, seed=seed, cost=cost, rates=COSTS[cost], delay=delay, cash=CASH,
                source_returns=n, scored_returns=len(plan.returns), decisions=len(plan.folds),
                lookback=plan.lookback, hold=plan.hold, cap=plan.cap, shrinkage=plan.shrinkage,
                trials=trials)


def _simulate(data, plan, settings, *, draws, block, seed):
    """Draw once, fit once per path and replay each schedule at every requested setting."""
    if (type(draws) is not int or not 20 <= draws <= 10_000
            or type(block) is not int or not 1 <= block <= 63
            or type(seed) is not int or not 0 <= seed < 2**64
            or not settings or any(type(cost) is not str or cost not in COSTS
                                   or type(delay) is not int or delay not in (0, 2) for cost, delay in settings)):
        raise ValueError("Use 20–10000 draws, 1–63 session blocks, uint64 seed, dashboard cost and 0 or 2 delay")
    fixed = dict(parity=plan.targets, minimum=plan.minimum_targets, equal=plan.equal_targets,
                 passive=dict.fromkeys(plan.targets, PASSIVE))
    with localcontext(Context(prec=50)), np.errstate(all="raise"):
        source = _changes(data)
        n = len(source)
        rng = np.random.Generator(np.random.PCG64(seed))
        starts = rng.integers(n, size=(draws, (n + block - 1) // block))
        results = {key: [] for key in settings}
        distances = {key: [] for key in _METHODS}
        for row in starts:
            schedules, returns = _refit(data, plan, source[_indices(row, block, n)])
            for method, targets in schedules.items():
                distance = sum(_distance(w, fixed[method][i]) for i, w in targets.items())
                distances[method].append(float(distance / len(targets)))
            targets = {**schedules, **{k: fixed[k] for k in _CONTROLS},
                       **{k+"_frozen": fixed[k] for k in _METHODS}}
            for (cost, delay), records in results.items():
                records.append({k: _metrics(returns, v, cost, delay) for k, v in targets.items()})
        reports = {}
        for (cost, delay), records in results.items():
            original = {k: _metrics(plan.returns, v, cost, delay) for k, v in fixed.items()}
            reports[f"{cost}/{delay}"] = _report(plan, starts, distances, records, original, n,
                                                draws, block, seed, cost, delay)
        return reports


def refit_study(*, draws=199, block=21, seed=54, cost="base", delay=0):
    """Descriptive dispersion, with one refit per decision on every sampled path."""
    data = synthetic_dataset()
    return _simulate(data, walk_forward(data), [(cost, delay)], draws=draws, block=block,
                     seed=seed)[f"{cost}/{delay}"]


def refit_grid(data, plan, *, draws=99):
    """Use exactly the same return blocks across all six interactive execution settings."""
    return _simulate(data, plan, [(cost, delay) for cost in COSTS for delay in (0, 2)],
                     draws=draws, block=21, seed=54)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draws", type=int, default=199)
    parser.add_argument("--block", type=int, default=21)
    parser.add_argument("--seed", type=int, default=54)
    parser.add_argument("--cost", choices=sorted(COSTS), default="base")
    parser.add_argument("--delay", type=int, choices=(0, 2), default=0)
    args = parser.parse_args()
    try:
        result = refit_study(**vars(args))
    except (ArithmeticError, ValueError) as exc:
        parser.error(str(exc))
    print(json_bytes(result).decode(), end="")


if __name__ == "__main__":
    main()
