"""Seeded joint scenarios for a synthetic, frictionless buy-and-hold portfolio."""

import argparse
from collections.abc import Mapping
from datetime import date
from decimal import Context, Decimal, localcontext

import numpy as np

from quantlab.codec import json_bytes
from quantlab.contracts import ValidatedDataset
from quantlab.portfolio import aligned_bars, ordered_weights

# Treat float round trips back to the same high as recoveries.
_TOL = 1e-12


def _blocks(sample, rng, paths, horizon, block):
    """Circular moving blocks. Every asset follows the same sequence of rows."""
    starts = rng.integers(len(sample), size=(paths, (horizon + block - 1) // block))
    index = (starts[:, :, None] + np.arange(block)) % len(sample)
    return sample[index.reshape(paths, -1)[:, :horizon]]


def _fit_normal(sample):
    # Center relative to the first observation so constant columns have zero
    # dispersion. A rectangular factor also supports singular covariance.
    changes = sample - sample[0]
    offsets = changes.mean(axis=0)
    _, scale, vectors = np.linalg.svd(changes - offsets, full_matrices=False)
    return sample[0] + offsets, scale[:, None] * vectors / np.sqrt(len(sample) - 1)


def _growth(draws):
    # Compound each sleeve only once, before applying any mandate.
    return np.exp(np.cumsum(draws, axis=1))


def _portfolio_wealth(growth, weights):
    wealth = np.einsum("pta,a->pt", growth, weights)
    if not np.isfinite(wealth).all() or np.any(wealth <= 0):
        raise ValueError("Invalid simulated wealth")
    return np.pad(wealth, ((0, 0), (1, 0)), constant_values=1.0)


def _measure(wealth):
    """One worst episode per path, including an open episode at the horizon."""
    high = np.maximum.accumulate(wealth, axis=1)
    losses = 1 - wealth / high
    maximum = losses.max(axis=1)
    maximum[maximum <= _TOL] = 0
    trough = ((losses > _TOL) & (losses >= maximum[:, None] - _TOL)).argmax(axis=1)
    rows = np.arange(len(wealth))
    barrier = high[rows, trough, None] * (1 - _TOL)
    steps = np.arange(wealth.shape[1])
    reaches = wealth >= barrier
    peak = np.where(reaches & (steps <= trough[:, None]), steps, 0).max(axis=1)
    after = reaches & (steps > trough[:, None])
    recovered = (maximum > 0) & after.any(axis=1)
    end = np.where(recovered, after.argmax(axis=1), steps[-1])
    # Evaluate every episode separately from the deepest one. A recovered
    # crisis can be followed by an ongoing loss at the end of the path.
    last_high = np.maximum.accumulate(np.where(losses <= _TOL, steps, 0), axis=1)
    ages = steps - last_high
    return dict(terminal=wealth[:, -1], loss=maximum, recovered=recovered,
                longest_underwater=ages.max(axis=1), current_age=ages[:, -1],
                current_loss=np.where(ages[:, -1] > 0, losses[:, -1], 0.),
                peak_to_end=end - peak, trough_to_end=end - trough)


def _quantiles(values):
    if not len(values):
        return None
    # Use observed order statistics, including for discrete durations.
    return dict(zip(("p05", "p50", "p95"),
                    np.quantile(values, [.05, .5, .95], method="inverted_cdf").tolist(), strict=True))


def _summarize(parts):
    data = {k: np.concatenate([part[k] for part in parts]) for k in parts[0]}
    recovered = data["recovered"]
    loss = data["loss"]
    censored = (loss > 0) & ~recovered
    underwater = data["current_age"] > 0
    return dict(
        underwater_at_horizon=dict(
            paths=int(underwater.sum()), frequency=float(underwater.mean()),
            drawdown=_quantiles(data["current_loss"][underwater]),
            age_sessions=_quantiles(data["current_age"][underwater]),
        ),
        longest_underwater_sessions=_quantiles(data["longest_underwater"]),
        terminal_wealth_multiple=_quantiles(data["terminal"]),
        terminal_loss_frequency=float(np.mean(data["terminal"] < 1 - _TOL)),
        maximum_drawdown=_quantiles(loss),
        drawdown_at_least={f"{p}%": float(np.mean(loss >= p / 100 - _TOL)) for p in (1, 2, 5, 10, 20, 30, 50)},
        worst_episode=dict(
            no_drawdown_paths=int(np.sum(loss == 0)),
            recovered_paths=int(recovered.sum()),
            censored_paths=int(censored.sum()),
            peak_to_recovery_sessions=_quantiles(data["peak_to_end"][recovered]),
            trough_to_recovery_sessions=_quantiles(data["trough_to_end"][recovered]),
            censored_peak_age_sessions=_quantiles(data["peak_to_end"][censored]),
            censored_trough_age_sessions=_quantiles(data["trough_to_end"][censored]),
        ),
    )


def _paired(parts, control):
    """Count joint outcomes on matched paths. Positive relief means a shallower loss."""
    def differences(key):
        return np.concatenate([a[key] - b[key] for a, b in zip(parts, control, strict=True)])

    gain, relief = differences("terminal"), -differences("loss")
    # Rows run from higher to lower return. Columns run from smaller to larger loss.
    def category(delta):
        return np.where(delta > _TOL, 0, np.where(delta < -_TOL, 2, 1))

    counts = np.bincount(3 * category(gain) + category(relief), minlength=9)
    return dict(counts=counts.reshape(3, 3).tolist(), return_gap=_quantiles(gain),
                drawdown_relief=_quantiles(relief))


def simulate_risk(
    dataset: ValidatedDataset, weights: Mapping[str, Decimal], *,
    paths: int = 2000, horizon: int = 252, block: int = 21, seed: int = 52,
    first_session: date | None = None, last_session: date | None = None,
) -> dict:
    """Fit and simulate two models on the same complete synthetic XNYS window."""
    return simulate_mandates(dataset, [weights], paths=paths, horizon=horizon, block=block,
                             seed=seed, first_session=first_session, last_session=last_session)[0]


def simulate_mandates(
    dataset: ValidatedDataset, mandates: list[Mapping[str, Decimal]], *,
    paths: int, horizon: int, block: int, seed: int,
    first_session: date | None = None, last_session: date | None = None,
) -> list[dict]:
    """Generate each draw once. For multiple mandates, compare each with the first."""
    for name, value, lower, upper in (
        ("paths", paths, 1, 100_000), ("horizon", horizon, 1, 10_000),
        ("block", block, 1, 10_000), ("seed", seed, 0, 2**63 - 1),
    ):
        if type(value) is not int or not lower <= value <= upper:
            raise ValueError(f"Expected {name} integer in [{lower}, {upper}]")
    if not isinstance(mandates, list) or not mandates:
        raise ValueError("Supply at least one mandate")
    if paths * len(mandates) > 1_000_000 or paths * horizon * len(mandates) > 100_000_000:
        raise ValueError("Reduce path count, horizon or number of mandates")
    ordered = [ordered_weights(mandate) for mandate in mandates]
    symbols = ordered[0][0]
    if any(names != symbols for names, _ in ordered):
        raise ValueError("Paired mandates must have identical symbols, including zero weights")
    if paths * horizon * len(symbols) > 100_000_000:
        raise ValueError("Reduce paths, horizon or asset count to at most 100 million simulated asset returns")
    panel = aligned_bars(dataset, symbols, first_session=first_session, last_session=last_session)
    if len(panel) < 3 or block >= len(panel):
        raise ValueError("Expected two or more returns and a block no longer than the sample")
    allocations = [np.array(target, dtype=float) for _, target in ordered]
    if any(w and not f for (_, target), allocation in zip(ordered, allocations, strict=True)
           for w, f in zip(target, allocation, strict=True)):
        raise ValueError("Weights exceed simulation precision")
    with localcontext(Context(prec=50)):
        gross = np.array([
            [float(b.adjusted_close / a.adjusted_close) for a, b in zip(prev, curr, strict=True)]
            for prev, curr in zip(panel, panel[1:])
        ])
    if not np.isfinite(gross).all() or np.any(gross <= 0):
        raise ValueError("Returns exceed simulation precision")

    # Fixed stream order and bounded batches for repeatable, low-memory runs.
    streams = np.random.SeedSequence(seed).spawn(2)
    batch = max(1, 250_000 // (horizon * len(symbols)))
    models = [{} for _ in ordered]
    try:
        with np.errstate(all="raise"):
            sample = np.log(gross)
            mean, factor = _fit_normal(sample)
            for model, stream in zip(("circular_block", "gaussian_log"), streams, strict=True):
                rng = np.random.Generator(np.random.PCG64(stream))
                batches = [[] for _ in ordered]
                for start in range(0, paths, batch):
                    count = min(paths - start, batch)
                    if model == "circular_block":
                        draws = _blocks(sample, rng, count, horizon, min(block, horizon))
                    else:
                        shocks = rng.standard_normal((count, horizon, len(factor)))
                        draws = mean + shocks @ factor
                    growth = _growth(draws)
                    for parts, allocation in zip(batches, allocations, strict=True):
                        parts.append(_measure(_portfolio_wealth(growth, allocation)))
                for result, parts in zip(models, batches, strict=True):
                    result[model] = _summarize(parts)
                    if len(ordered) > 1:
                        result[model]["vs_first"] = _paired(parts, batches[0])
    except (FloatingPointError, np.linalg.LinAlgError) as exc:
        raise ValueError("Scenario calculation exceeded numerical limits") from exc
    common = dict(
        data_kind=dataset.manifest.data_kind, snapshot_sha256=dataset.manifest.snapshot_sha256,
        first_session=panel[0][0].session, last_session=panel[-1][0].session,
        calibration_intervals=len(sample),
        policy="buy_and_hold_zero_fees", paths_per_model=paths, horizon_sessions=horizon,
        block_sessions=block, effective_block_sessions=min(block, horizon), seed=seed, rng="PCG64", numpy=np.__version__,
    )
    return [dict(common, weights=dict(zip(symbols, target, strict=True)), models=result)
            for (_, target), result in zip(ordered, models, strict=True)]


def main():
    from quantlab.dashboard.builder import synthetic_dataset

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths", type=int, default=2000)
    parser.add_argument("--horizon", type=int, default=252, help="future trading sessions")
    parser.add_argument("--block", type=int, default=21, help="bootstrap block length in trading sessions")
    parser.add_argument("--seed", type=int, default=52)
    args = parser.parse_args()
    weights = {"SPY": Decimal(".6"), "IEF": Decimal(".2"), "BIL": Decimal(".2")}
    try:
        report = simulate_risk(synthetic_dataset(), weights, **vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    print(json_bytes(report).decode(), end="")


if __name__ == "__main__":
    main()
