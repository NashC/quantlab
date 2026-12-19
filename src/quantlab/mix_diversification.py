"""P38.3 Compare actual mix volatility with a daily equal-weight risk decomposition."""

from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.historian import require

COMPONENTS = ("equal", "relative_126", "absolute", "volatility")


def _center(values):
    mean = sum(values) / len(values)
    return [x - mean for x in values]


def _dot(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True))


def evaluate(returns):
    """Use aligned 2011–2025 net returns. Undefined correlations and shares are null."""
    names = {*COMPONENTS, "mix", *("omit_" + k for k in COMPONENTS)}
    n = sum(day >= "2011" for day in history_accounts.sessions())
    require(isinstance(returns, dict) and returns.keys() == names, "Expected nine P38 accounts")
    require(n >= 2 and all(isinstance(row, list) and len(row) == n
                           and all(isinstance(x, D) and x.is_finite() and x > -1 for x in row)
                           for row in returns.values()), "Incomplete or invalid P38 net returns")
    with localcontext(Context(prec=96)):
        centered = {k: _center(returns[k]) for k in (*COMPONENTS, "mix")}
        ss = {k: _dot(x, x) for k, x in centered.items()}
        vol = {k: (v * 252 / (n-1)).sqrt() for k, v in ss.items()}
        correlation = {}
        for k in COMPONENTS:
            correlation[k] = {}
            for j in COMPONENTS:
                denominator = (ss[k] * ss[j]).sqrt()
                correlation[k][j] = str(_dot(centered[k], centered[j]) / denominator) if denominator else None

        # For equal weights the common factor cancels. Use summed component returns
        # directly so an exactly hedged portfolio has no residual rounding variance.
        aggregate = _center([sum(row) for row in zip(*(returns[k] for k in COMPONENTS), strict=True)])
        variance = _dot(aggregate, aggregate)
        shares = {k: str(_dot(centered[k], aggregate) / variance) if variance else None
                  for k in COMPONENTS}
        ratio = sum(vol[k] for k in COMPONENTS) / len(COMPONENTS) / vol["mix"] if vol["mix"] else None
        return dict(correlation=correlation, volatility={k: str(v) for k, v in vol.items()},
                    risk_shares=shares, ratio=str(ratio) if ratio is not None else None)
