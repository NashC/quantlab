"""P31.4 paired inference on already-scored paths, conditional on the chosen universe.

Circular moving blocks assume approximately stationary monthly differences and
treat the last and first months as adjacent. Intervals are pointwise. Holm
covers only these nine two-sided comparisons, not previous research choices.
"""

from decimal import Context, Decimal as D, localcontext
from random import Random

from quantlab import history_accounts
from quantlab.historian import require

BLOCK = 6
DRAWS = 4000
SEED = 3104
_SCALE = 10**40


def _months(rows, days):
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete return path")
    linked = {}
    for day, value in zip(days, rows, strict=True):
        require(isinstance(value, D) and value.is_finite() and value > -1, "Invalid daily net return")
        month = day[:7]
        linked[month] = linked.get(month, D(1)) * (1 + value)
    # Integer log units keep sums and ties independent of draw order.
    return [round(factor.ln() * _SCALE) for factor in linked.values()]


def _draws(n):
    rng = Random(SEED)
    return [[rng.randrange(n) for _ in range(n // BLOCK)] for _ in range(DRAWS)]


def _holm(tails):
    # Each count includes the observed test once, giving minimum p = 1/(DRAWS+1).
    peak = 0
    adjusted = {}
    for i, key in enumerate(sorted(tails, key=tails.get)):
        peak = max(peak, (len(tails) - i) * tails[key])
        adjusted[key] = str(min(D(1), D(peak) / (DRAWS + 1)))
    return adjusted


def _annual(total, months):
    return str(D(total * 12) / (months * _SCALE))


def _sample(path, starts):
    n = len(path)
    total = sum(path)
    wrapped = path + path[:BLOCK-1]
    sums = [sum(wrapped[i:i+BLOCK]) for i in range(n)]
    draws = sorted(sum(sums[i] for i in indices) for indices in starts)
    # Center each bootstrap sum under the zero-advantage null and count ties.
    tail = 1 + sum(abs(draw - total) >= abs(total) for draw in draws)
    cut = DRAWS // 40
    years = {str(2008+i): sum(path[i*12:(i+1)*12]) for i in range(18)}
    omissions = {year: _annual(total - value, n-12) for year, value in years.items()}
    omissions["2008–2009"] = _annual(total - years["2008"] - years["2009"], n-24)
    return dict(low=_annual(draws[cut], n), high=_annual(draws[-cut-1], n), omissions=omissions), tail


def _audit_omissions(rows, reference, days, omitted):
    # Reconstruct the ratio from daily changes independently of monthly block indexing.
    years = {}
    for day, r, b in zip(days, rows, reference, strict=True):
        key = day[:4]
        years[key] = years.get(key, D(1)) * (1 + r) / (1 + b)
    logs = {year: factor.ln() for year, factor in years.items()}
    require(omitted.keys() == set(logs) | {"2008–2009"}, "Incomplete P31 deletions")
    for name, actual in omitted.items():
        retained = [v for k, v in logs.items() if k not in name.split("–")]
        require(abs(D(actual) - sum(retained)/len(retained)) < D("1e-35"), "Incorrect omitted-period gap")


def evaluate(returns, days, benchmarks):
    """Annual log growth differences. Delete realized months without resetting any account."""
    require(days == history_accounts.sessions(), "Expected the P29 calendar")
    require(isinstance(returns, dict) and isinstance(benchmarks, dict) and len(benchmarks) == 9
            and all(isinstance(k, str) and isinstance(v, str) and k != v and k in returns and v in returns
                    for k, v in benchmarks.items()), "Expected nine paired comparisons")
    with localcontext(Context(prec=70)):
        paths = {key: _months(returns[key], days) for key in set(benchmarks) | set(benchmarks.values())}
        # Use the same sampled dates for all strategies and controls, including entry fees.
        starts = _draws(216)
        result, tails = {}, {}
        for key, control in sorted(benchmarks.items()):
            path = [a-b for a, b in zip(paths[key], paths[control], strict=True)]
            result[key], tails[key] = _sample(path, starts)
        for key, value in _holm(tails).items():
            result[key]["adjusted_p"] = value
            _audit_omissions(returns[key], returns[benchmarks[key]], days, result[key]["omissions"])
        return result
