"""Configured ETF portfolios on completed signal-close histories."""
import numpy as np

from quantlab.archive_rules import _returns
from quantlab.etf_signals import eligible
from quantlab.historian import ENCODED_SYMBOL, require


METHODS = ("fixed", "trend", "inverse_volatility")


def allocate(names, history, weights, method):
    """Return targets in input column order. Unallocated capital stays in cash.

    Trend screens each sleeve separately. Inverse volatility normalizes the
    configured weights divided by trailing 63-session sample volatility.
    """
    history = _returns(history, 252)
    require(isinstance(names, (tuple, list)) and len(names) == history.shape[1]
            and all(type(s) is str and ENCODED_SYMBOL.fullmatch(s) for s in names)
            and len(set(names)) == len(names), "Expected distinct ETFs aligned with history")
    require(type(method) is str and method in METHODS, "Invalid ETF portfolio method")
    require(type(weights) is dict and weights.keys() <= set(names)
            and all(type(w) is int and 0 <= w <= 100 for w in weights.values())
            and sum(weights.values()) == 100, "Choose ETFs with whole percentages totaling 100")
    target = np.array([weights.get(name, 0) for name in names], dtype=np.float64) / 100
    live = target > 0
    if method == "trend":
        target[live] *= eligible(history[:, live], "trend", 200)
    elif method == "inverse_volatility":
        recent = history[-63:, live]
        # Translation keeps a flat nonzero series at exactly zero volatility.
        sigma = (recent - recent[0]).std(axis=0, ddof=1)
        require(np.isfinite(sigma).all() and (sigma > 0).all(),
                "Inverse volatility requires positive 63-session volatility for each weighted ETF")
        relative = target[live] * (sigma.min() / sigma)
        target[live] = relative / relative.sum()
    return target
