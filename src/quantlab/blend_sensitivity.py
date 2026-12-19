"""P34.3 measure sensitivity to omitting a momentum horizon within each execution case."""

from decimal import Context, Decimal, InvalidOperation, localcontext

from quantlab.historian import require

SINGLES = ("relative_105", "relative_126", "relative_147")
OMISSIONS = ("omit_105", "omit_126", "omit_147")
SCENARIOS = ("monthly", "cost15", "delay")
METRICS = ("cagr", "max_drawdown", "turnover", "cost_usd")


def _value(summary, metric):
    require(isinstance(summary, dict) and isinstance(summary.get(metric), str), f"Missing {metric}")
    try:
        value = Decimal(summary[metric])
    except InvalidOperation:
        raise ValueError(f"Invalid {metric}") from None
    require(value.is_finite() and (value >= -1 if metric == "cagr" else value >= 0)
            and (metric != "max_drawdown" or value <= 1), f"Invalid {metric}")
    return value


def evaluate(accounts):
    """Compare in native units, retaining the sign of blend minus equal weight."""
    require(isinstance(accounts, dict) and accounts.keys() == {"blend", "equal", *SINGLES, *OMISSIONS},
            "Expected the eight P34 portfolios")
    require(all(isinstance(row, dict) and row.keys() == set(SCENARIOS) for row in accounts.values()),
            "Unexpected P34 execution cases")
    result = {}
    with localcontext(Context(prec=96)):
        for scenario in SCENARIOS:
            result[scenario] = {}
            for metric in METRICS:
                values = {k: _value(row[scenario], metric) for k, row in accounts.items()}
                singles = [values[k] for k in SINGLES]
                omissions = [values[k] for k in OMISSIONS]
                result[scenario][metric] = dict(
                    single_range=str(max(singles) - min(singles)),
                    omission_range=str(max(omissions) - min(omissions)),
                    max_shift=str(max(abs(x - values["blend"]) for x in omissions)),
                    vs_equal=str(values["blend"] - values["equal"]),
                )
    return result
