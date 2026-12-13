"""Descriptive comparisons of aligned, verified buy-and-hold ledgers."""

from decimal import Context, Decimal, localcontext
from fractions import Fraction
from statistics import median

from quantlab.calendar import xnys

HORIZONS = (252, 756, 1260)


def _underwater(days, path, cash):
    # Index zero is the pre-fee peak, at the same instant as the entry close.
    dates, wealth = [days[0], *days], [cash, *path]
    peak = trough = total = 0
    episodes = []
    for i in range(1, len(wealth)):
        if wealth[i] < wealth[peak]:
            total += 1
            if wealth[i] < wealth[trough]:
                trough = i
            if i < len(path):
                continue
        if trough > peak:
            recovered = wealth[i] >= wealth[peak]
            episodes.append(dict(
                peak=dates[peak] if peak else "initial_cash", trough=dates[trough],
                recovery=dates[i] if recovered else None, end=dates[i],
                loss=1 - wealth[trough] / wealth[peak],
                closes_below=i - peak - int(recovered),
                elapsed_days=(dates[i] - dates[peak]).days,
                days_from_trough=(dates[i] - dates[trough]).days,
            ))
        peak = trough = i
    durations = [e["elapsed_days"] for e in episodes if e["recovery"] is not None]
    return dict(
        closes_below=total, fraction_below=Decimal(total) / len(path),
        recovered=len(durations),
        median_recovery_days=median(map(Decimal, durations)) if durations else None,
        longest=max(episodes, key=lambda e: e["elapsed_days"], default=None),
        current=episodes[-1] if episodes and episodes[-1]["recovery"] is None else None,
    )


def _returns(path, intervals):
    return [(end - start) / start for start, end in zip(path, path[intervals:])]


def _windows(path, intervals):
    # Compare exact ratios of the recorded balances. Rounding each quotient
    # first can erase small wins, ties or differences between two minima.
    return [end / start - 1 for start, end in zip(path, path[intervals:])]


def _rolling(days, path, benchmark, intervals):
    def decimal(x):
        return Decimal(x.numerator) / x.denominator

    values = _windows(path, intervals)
    if not values:
        return None
    excess = [r - b for r, b in zip(values, benchmark, strict=True)]
    worst = values.index(min(values))
    relative = excess.index(min(excess))
    wins, ties = sum(x > 0 for x in excess), excess.count(0)
    return dict(windows=len(values), wins=wins, ties=ties, losses=len(values) - wins - ties,
                win_rate=Decimal(wins) / len(values), median_return=decimal(median(values)),
                worst_return=decimal(values[worst]), worst_start=days[worst], worst_end=days[worst + intervals],
                benchmark_same_window=decimal(benchmark[worst]),
                median_excess_return=decimal(median(excess)), worst_excess_return=decimal(excess[relative]),
                worst_excess_start=days[relative], worst_excess_end=days[relative + intervals],
                portfolio_at_worst_excess=decimal(values[relative]),
                benchmark_at_worst_excess=decimal(benchmark[relative]))


def robustness(portfolios):
    """Compare all holdings to passive 80/20. Entry fees affect underwater episodes only."""
    benchmark = portfolios["passive"]
    days = [row.session for row in benchmark.ledger]
    if len(days) < 2 or days[-1] <= days[0]:
        raise ValueError("Expected at least two ordered closes")
    calendar = xnys(days[0], days[-1])
    if days != [d.date() for d in calendar.sessions_in_range(days[0], days[-1])]:
        raise ValueError("Missing or unexpected XNYS close")
    paths = {}
    for arm, p in portfolios.items():
        if ([row.session for row in p.ledger] != days or p.snapshot_sha256 != benchmark.snapshot_sha256
                or p.data_kind != benchmark.data_kind or p.starting_cash_usd != benchmark.starting_cash_usd
                or p.fee_basis_points_per_leg != benchmark.fee_basis_points_per_leg):
            raise ValueError("Robustness comparisons require aligned ledgers")
        paths[arm] = [row.wealth_after_fees_usd for row in p.ledger]
        if any(not x.is_finite() or x <= 0 for x in [p.starting_cash_usd, *paths[arm]]):
            raise ValueError("Expected finite, positive portfolio balances")

    with localcontext(Context(prec=50)):
        ref = paths["passive"]
        balances = {arm: list(map(Fraction, path)) for arm, path in paths.items()}
        rolling = {n: _windows(balances["passive"], n) for n in HORIZONS}
        daily = _returns(ref, 1)
        groups = {"up": [i for i, r in enumerate(daily) if r > 0],
                  "down": [i for i, r in enumerate(daily) if r < 0]}
        results = {}
        for arm, path in paths.items():
            changes = _returns(path, 1)
            capture = {}
            for sign, indices in groups.items():
                # Ratio of arithmetic means over the same benchmark-selected dates.
                capture[sign] = (sum(changes[i] for i in indices) / sum(daily[i] for i in indices)
                                 if indices else None)
            results[arm] = dict(
                capture=capture, underwater=_underwater(days, path, benchmark.starting_cash_usd),
                rolling={str(n): _rolling(days, balances[arm], b, n) for n, b in rolling.items()},
            )
        return dict(benchmark="passive", up_intervals=len(groups["up"]), down_intervals=len(groups["down"]),
                    flat_intervals=len(daily) - sum(map(len, groups.values())), portfolios=results)
