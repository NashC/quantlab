"""P83.2–3. Compose ETF filters, rankings, risk sizing and cash limits."""

import numpy as np

from quantlab.archive_engine import _scores
from quantlab.historian import require


FIELDS = frozenset(("sma", "positive", "max_volatility", "max_drawdown", "allocation",
                    "cap_pct", "cash_pct"))
_SHRINK = .20  # Same diagonal shrinkage as multi_weights and rotation_allocation.


def validate(settings):
    """Validate just the additional controls. The engine validates the full plan."""
    require(type(settings) is dict and FIELDS <= settings.keys(), "Incomplete strategy controls")
    for key, allowed in (("sma", (0, 50, 100, 200)), ("max_volatility", range(501)),
                         ("max_drawdown", range(101)), ("cap_pct", range(1, 101)),
                         ("cash_pct", range(101))):
        require(type(settings[key]) is int and settings[key] in allowed, f"Invalid {key}")
    require(type(settings["positive"]) is bool, "Expected a positive momentum switch")
    require(type(settings["allocation"]) is str and settings["allocation"] in
            ("equal", "inverse_volatility", "risk_parity"), "Unknown allocation method")


def _returns(data, rows):
    require(isinstance(data, np.ndarray) and not np.ma.isMaskedArray(data)
            and data.dtype == np.float64 and data.ndim == 2 and data.shape[0] == rows
            and np.isfinite(data).all() and (data > -1).all(), "Invalid return history")
    return np.asarray(data)


def select(returns, volume, settings, *, counts=None):
    """Use 252 completed returns ending at the signal close. Columns are in ticker order.

    The passive control follows liquidity only. Trend compares the last total-return
    level to the mean of the last N closes. Drawdown includes the initial close of
    the ranking window. A short selection leaves fewer positions, possibly none.
    """
    validate(settings)
    returns = _returns(returns, 252)
    width, top = settings["lookback"], settings["top_n"]
    minimum = settings["min_dollar_volume"]
    require(type(width) is int and width in (63, 126, 252) and type(top) is int
            and 0 <= top <= returns.shape[1] and type(minimum) is int
            and 0 <= minimum <= 10**12, "Invalid selection settings")
    ranking = settings["ranking"]
    require(type(ranking) is str and ranking in ("momentum", "low_volatility", "risk_adjusted"),
            "Unknown ranking")
    eligible = np.arange(returns.shape[1])
    if minimum:
        require(isinstance(volume, np.ndarray) and not np.ma.isMaskedArray(volume)
                and volume.shape == returns.shape and volume.dtype.kind in "iuf"
                and np.isfinite(volume).all() and (volume >= 0).all(), "Missing dollar volume")
        eligible = np.flatnonzero(volume[-63:].mean(axis=0, dtype=np.float64) >= minimum)
    if counts is not None:
        counts.update(liquid=len(eligible), passing=0)
    if not len(eligible):
        return eligible, eligible.copy()

    window = returns[-width:, eligible]
    passed = np.ones(len(eligible), dtype=bool)
    if settings["positive"]:
        passed &= np.log1p(window).sum(axis=0).round(12) > 0
    if settings["max_volatility"]:
        annual = window.std(axis=0, ddof=1) * np.sqrt(252)
        passed &= annual.round(12) <= settings["max_volatility"] / 100
    if settings["max_drawdown"]:
        # Cumulative return from each possible earlier peak to this close.
        worst = np.log1p(window[::-1]).cumsum(axis=0).min(axis=0)
        passed &= (-np.expm1(np.minimum(worst, 0))).round(12) <= settings["max_drawdown"] / 100
    sma = settings["sma"]
    if sma:
        # Divide the final SMA levels by the first of the N closes in the window.
        levels = np.log1p(returns[1-sma:, eligible]).cumsum(axis=0)
        average = np.logaddexp.reduce(levels, axis=0, initial=0.) - np.log(sma)
        passed &= (levels[-1] - average).round(12) > 0
    picked = eligible[passed]
    if counts is not None:
        counts["passing"] = len(picked)
    if 0 < top < len(picked):
        scores = _scores(window[:, passed], ranking)
        require(np.isfinite(scores).all(), "Invalid ranking score")
        picked = picked[np.argsort(-scores.round(12), kind="stable")[:top]]
    return eligible, picked


def _parity(z):
    """Solve x * (R x) = 1 in volatility units without an N by N covariance.

    R = d I + A' A. For y = A x, each x is the positive root of
    d x² + (A' y) x - 1 = 0. Newton's method solves y - A x(y) = 0 in
    at most lookback dimensions. Line search and an explicit budget check
    prevent accepting an unconverged allocation.
    """
    a = z * np.sqrt(1 - _SHRINK)
    if a.shape[1] < a.shape[0]:
        a = np.linalg.qr(a, mode="r")
    eye = np.eye(len(a))
    y = np.zeros(len(a))

    def solve(point):
        b = a.T @ point
        root = np.hypot(b, 2 * np.sqrt(_SHRINK))
        # Rationalize the root where a positive b would cause cancellation.
        values = np.where(b >= 0, 2 / (root + np.maximum(b, 0)), (root - b) / (2 * _SHRINK))
        return values, point - a @ values, root

    x, residual, root = solve(y)
    for _ in range(64):
        if np.max(np.abs(x * (_SHRINK*x + a.T @ (a @ x)) - 1)) < 1e-10:
            return x
        jacobian = eye + (a * (x / root)) @ a.T
        delta = np.linalg.solve(jacobian, residual)
        norm = residual @ residual
        for _ in range(30):
            trial = y - delta
            values, err, root = solve(trial)
            if err @ err < norm:
                y, x, residual = trial, values, err
                break
            delta *= .5
        else:
            break
    raise ValueError("Risk parity did not converge")


def _cap(relative, budget, cap):
    """Redistribute excess in proportion to uncapped weights until capacity runs out."""
    if len(relative)*cap <= budget:
        return np.full(len(relative), cap)
    require(np.isfinite(relative).all() and (relative > 0).all(), "Invalid sizing ratios")
    order = np.argsort(-relative, kind="stable")
    sorted_values = relative[order]
    remaining = sorted_values[::-1].cumsum()[::-1]
    ratios = (budget - cap*np.arange(len(relative))) / remaining
    i = np.flatnonzero(ratios * sorted_values <= cap)[0]
    weights = np.minimum(relative * ratios[i], cap)
    require((weights > 0).all() and abs(weights.sum()-budget) < 1e-12, "Invalid allocation")
    return weights


def allocate(window, settings):
    """Return portfolio weights and shares of modeled variance after applying caps.

    Cap and cash percentages are fractions of total capital. Any unused capacity
    stays in cash. Hedging contributions can be negative. For zero modeled
    variance all contributions are zero.
    """
    validate(settings)
    width = settings["lookback"]
    require(type(width) is int and width in (63, 126, 252), "Invalid allocation lookback")
    window = _returns(window, width)
    count = window.shape[1]
    budget = (100-settings["cash_pct"]) / 100
    if not count or not budget:
        return np.zeros(count), np.zeros(count)
    centered = window - window[0]
    centered -= centered.mean(axis=0)
    centered /= np.sqrt(width-1)
    variance = np.einsum("ij,ij->j", centered, centered)
    method = settings["allocation"]
    relative = np.ones(count)
    if method != "equal":
        require((variance > 0).all(), "Risk sizing requires positive volatility")
        sigma = np.sqrt(variance)
        if method == "risk_parity":
            relative = _parity(centered / sigma)
        relative /= sigma
    weights = _cap(relative, budget, settings["cap_pct"] / 100)
    marginal = (1-_SHRINK) * (centered.T @ (centered @ weights)) + _SHRINK * variance * weights
    effects = weights * marginal
    total = effects.sum()
    require(np.isfinite(total) and total >= 0, "Invalid portfolio variance")
    risk = effects / total if total else np.zeros(count)
    require(np.isfinite(risk).all(), "Invalid risk contributions")
    return weights, risk
