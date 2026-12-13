"""Conditional uncertainty and persistence across matched synthetic execution paths."""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Context, Decimal, localcontext
from itertools import pairwise
from math import isfinite

from quantlab.attribution import verify_accounting
from quantlab.codec import digest, json_bytes
from quantlab.execution import ExecutionResult, holding_periods
from quantlab.statistical_validation import validate_grid

_TOL = Decimal("1e-40")


def _daily(path, dates, benchmark, factors):
    """Use the same pre-trade boundaries as holding_periods, including entry costs."""
    ledger = path.ledger
    if (len(ledger) != len(dates) or path.unfilled
            or ledger[0].decision != 0 or ledger[-1].decision is not None
            or path.starting_cash != benchmark.starting_cash
            or path.delay != benchmark.delay or path.commission_bps != benchmark.commission_bps
            or path.half_spread_bps != benchmark.half_spread_bps
            or path.slippage_bps != benchmark.slippage_bps):
        raise ValueError("Expected matching cash, costs and completed fills with subsequent returns")

    # Ledgers are indexed, not dated. Check the implied price moves wherever
    # an asset was held, including when only the non-benchmark variants held it.
    verify_accounting(path)
    bases = []
    for i, mark in enumerate(ledger):
        if mark.decision != benchmark.ledger[i].decision:
            raise ValueError("Mismatched walk-forward fills")
        bases.append(sum(mark.marked.values()) if i else path.starting_cash)
        if i:
            for symbol, previous in ledger[i - 1].holdings.items():
                if not previous and mark.marked[symbol]:
                    raise ValueError("Unheld asset earned a return")
                if previous:
                    move = mark.marked[symbol] / previous
                    common = factors.setdefault((i, symbol), move)
                    if move <= 0 or abs(move - common) > _TOL * move:
                        raise ValueError("Different underlying returns on matched walk paths")
    if path.ending_wealth != ledger[-1].wealth:
        raise ValueError("Ending wealth does not match final mark")
    bases[-1] = path.ending_wealth
    return {day: b / a - 1 for day, (a, b) in zip(dates[1:], pairwise(bases), strict=True)}


def _persistence(path, benchmark_periods, gaps):
    """Summarize actual fill windows, preserving unequal lengths and the last stub."""
    periods = []
    omitted = []
    wins = ties = 0
    total = sum(gaps)
    for p, ref in zip(holding_periods(path), benchmark_periods, strict=True):
        excess = p.net_return - ref.net_return
        if not all(map(isfinite, (excess, p.net_return, ref.net_return))):
            raise ValueError("Holding-period return exceeds dashboard precision")
        wins += excess > _TOL
        ties += abs(excess) <= _TOL
        part = gaps[p.filled:p.through]
        omitted.append((total - sum(part)) / (len(gaps) - len(part)))
        periods.append(dict(filled=p.filled, through=p.through, gain=float(p.net_return),
                            benchmark_gain=float(ref.net_return), excess=float(excess)))
    return dict(wins=wins, ties=ties, periods=periods,
                leave_one_out_range=[float(min(omitted)), float(max(omitted))])


def walk_confidence(
    sessions: Sequence[date], benchmark: ExecutionResult, variants: Mapping[str, ExecutionResult],
    *, block: int = 21, draws: int = 4999, seed: int = 54, alpha: float = .05,
    sensitivity_blocks: Sequence[int] = (),
) -> dict:
    """Compare one predeclared family on one P6 schedule and cost profile.

    Supply the plan's complete close grid, including the entry close. The
    bootstrap resamples realized daily gaps jointly, without refitting. Its
    intervals and Holm adjustment only apply within this one comparison.
    """
    if (len(sessions) < 3 or any(type(d) is not date for d in sessions)
            or any(a >= b for a, b in pairwise(sessions))):
        raise ValueError("Use ascending unique session dates including the entry close")
    if (not isinstance(variants, Mapping) or not 2 <= len(variants) <= 100
            or any(not isinstance(k, str) or not k or k.strip() != k for k in variants)):
        raise ValueError("Provide 2–100 distinct named variants")
    if (any(type(n) is not int for n in sensitivity_blocks)
            or len(set(sensitivity_blocks)) != len(sensitivity_blocks) or block in sensitivity_blocks):
        raise ValueError("Use distinct additional block lengths")
    dates = [d.isoformat() for d in sessions]
    names = sorted(variants)
    factors = {}
    with localcontext(Context(prec=50)):
        base = _daily(benchmark, dates, benchmark, factors)
        windows = holding_periods(benchmark)
        if len(windows) < 2:
            raise ValueError("Persistence requires at least two filled holding periods")
        grid = {i: _daily(variants[name], dates, benchmark, factors) for i, name in enumerate(names)}
        stats = validate_grid(dates[1:], base, grid, block=block, draws=draws, seed=seed, alpha=alpha)
        trials = {}
        for row in stats["trials"]:
            i = row["parameter"]
            gaps = [grid[i][day] - base[day] for day in dates[1:]]
            fields = ("mean_daily_excess", "simultaneous_ci", "p_holm", "status")
            trials[names[i]] = dict(
                **{k: row[k] for k in fields},
                **_persistence(variants[names[i]], windows, gaps),
            )
        # Reuse the exact daily comparison and family. Vary only the run length.
        for length in sorted(sensitivity_blocks):
            alternate = validate_grid(dates[1:], base, grid, block=length, draws=draws, seed=seed, alpha=alpha)
            for row in alternate["trials"]:
                name = names[row["parameter"]]
                trials[name].setdefault("sensitivity", {})[str(length)] = {
                    k: row[k] for k in ("simultaneous_ci", "p_holm", "status")
                }
    identity = digest(json_bytes([dates[0], names, stats["input_sha256"],
                                  [(w.scheduled, w.filled) for w in windows]]))
    return dict(schema=1, purpose="conditional_walk_diagnostic", research_authorized=False,
                input_sha256=identity, entry=dates[0], through=dates[-1], sessions=len(base),
                **stats["settings"], trials=trials)
