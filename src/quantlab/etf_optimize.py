"""Long-only ETF optimization with homogeneous upper bounds."""
import numpy as np

from quantlab.archive_rules import _returns
from quantlab.historian import require


METHODS = ("min_variance", "risk_parity")


def _solve(cov, cap, parity):
    """Normalize only after minimizing a strictly convex objective.

    With x = scale * weights, x_i <= cap * sum(x) enforces each position
    cap. Minimizing x'Cx/2 - sum(x) over scale minimizes portfolio variance
    over weights. Replacing sum(x) by sum(log(x)) gives equal risk budgets
    absent bounds and constrained risk budgeting when some bounds bind.
    """
    n = len(cov)
    limits = np.eye(n) - cap
    if not parity:
        limits = np.vstack((limits, -np.eye(n)))
    active = []
    x = np.ones(n)
    for _ in range(256):
        grad = cov @ x - (1 / x if parity else 1.)
        hessian = cov + np.diag(1 / x**2) if parity else cov
        # A Newton step in the null space preserves the current binding limits.
        binding = limits[active]
        basis = np.linalg.qr(binding.T, mode="complete")[0][:, len(active):]
        step = basis @ np.linalg.solve(basis.T @ hessian @ basis, -basis.T @ grad)
        if np.max(abs(step) / (1 + x)) <= 1e-11:
            dual = np.linalg.lstsq(binding.T, -grad, rcond=None)[0]
            if active and dual.min() < -1e-10:
                active.pop(int(dual.argmin()))
                continue
            require(np.max(abs(grad + binding.T @ dual)) <= 1e-8,
                    "ETF optimizer did not reach stationarity")
            return np.maximum(x, 0) / np.maximum(x, 0).sum()

        # Stop at the first new constraint. Ignore tangential roundoff.
        slope = limits @ step
        slope[active] = 0.
        rising = np.flatnonzero(slope > 1e-13 * np.max(abs(step)))
        alpha, hit = 1., None
        if rising.size:
            times = -(limits[rising] @ x) / slope[rising]
            k = int(times.argmin())
            if times[k] < 1:
                alpha, hit = max(0., float(times[k])), int(rising[k])
        if parity:
            # Require positive holdings and sufficient decrease in log objective.
            for _ in range(64):
                trial = x + alpha * step
                if (trial > 0).all():
                    change = alpha * (step @ cov @ (trial+x))/2 - np.log1p(alpha * step/x).sum()
                    if change <= .0001 * alpha * (grad @ step) + 1e-14:
                        break
                alpha *= .5
                hit = None
            else:
                raise ValueError("ETF risk budget line search failed")
        x += alpha * step
        if hit is not None:
            active.append(hit)
    raise ValueError("ETF optimization did not converge")


def optimize(history, method, cap_pct):
    """Use 252 completed returns and 20% shrinkage toward diagonal covariance."""
    history = _returns(history, 252)
    n = history.shape[1]
    require(1 <= n <= 30 and type(method) is str and method in METHODS, "Invalid ETF optimization")
    require(type(cap_pct) is int and 1 <= cap_pct <= 100 and n * cap_pct >= 100,
            "Choose a feasible ETF position cap")
    centered = history - history[0]
    centered -= centered.mean(axis=0)
    cov = centered.T @ centered / 251
    variance = np.diag(cov)
    require(np.isfinite(cov).all() and (variance > 0).all(),
            "ETF optimization requires positive variance for each fund")
    if cap_pct * n == 100:
        return np.full(n, 1/n)
    regularized = (.8 * cov + .2 * np.diag(variance)) / variance.max()
    try:
        weights = _solve(regularized, cap_pct / 100, method == "risk_parity")
    except np.linalg.LinAlgError as exc:
        raise ValueError("ETF optimization could not solve the covariance system") from exc
    require(np.isfinite(weights).all() and abs(weights.sum()-1) <= 1e-12
            and weights.min() >= 0 and weights.max() <= cap_pct/100 + 1e-12,
            "ETF optimization exceeded portfolio limits")
    return weights
