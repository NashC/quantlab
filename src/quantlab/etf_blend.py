"""Net aligned core and tactical targets before trading the portfolio."""
import numpy as np

from quantlab.historian import require


def _weights(values):
    require(not np.ma.isMaskedArray(values), "Missing ETF weights")
    array = np.asarray(values)
    require(array.ndim == 1 and array.size > 0 and array.dtype.kind in "iuf",
            "Expected a vector of ETF weights")
    weights = array.astype(np.float64, copy=False)
    require(np.isfinite(weights).all() and (weights >= 0).all()
            and weights.sum() <= 1 + 1e-12, "Invalid sleeve allocation")
    return weights


def combine(core, tactical, tactical_pct):
    """Combine corresponding tickers once, leaving both sleeves' cash uninvested."""
    require(type(tactical_pct) is int and 0 <= tactical_pct <= 100,
            "Tactical percentage must be a whole number from 0 to 100")
    a, b = _weights(core), _weights(tactical)
    require(a.shape == b.shape, "Expected aligned core and tactical holdings")
    return a*((100-tactical_pct)/100) + b*(tactical_pct/100)


def diagnostics(core, tactical, tactical_pct):
    """Overlap compares unscaled sleeves excluding cash. Count uses invested weights."""
    target = combine(core, tactical, tactical_pct)
    invested = float(target.sum())
    effective = 0.
    if invested:
        normalized = target/invested
        effective = 1/float(normalized @ normalized)
    return dict(overlap=float(np.minimum(core, tactical).sum(dtype=np.float64)),
                invested=invested, effective_count=effective, largest_weight=float(target.max()))
