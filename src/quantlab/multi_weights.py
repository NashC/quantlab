"""P27.3 ex-ante portfolio targets from completed daily return windows."""

from decimal import Context, Decimal as D, localcontext

from quantlab import research_engine, strategy_walk
from quantlab.historian import require
from quantlab.portfolio import ordered_weights

LOOKBACK = 252
SHRINKAGE = D(".20")
RESERVE = D(".20")
_GRID = D("1e-14")


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def _covariance(columns):
    # Center on an observation before averaging so a constant return always
    # has exactly zero variance, including a nonzero daily cash-like return.
    centered = []
    for values in columns:
        require(len(values) == LOOKBACK, "Incomplete allocation window")
        offsets = [v - values[0] for v in values]
        mean = sum(offsets) / LOOKBACK
        centered.append([v - mean for v in offsets])
    matrix = []
    for i, a in enumerate(centered):
        row = []
        for j, b in enumerate(centered):
            moment = _dot(a, b) / (LOOKBACK - 1)
            row.append(moment if i == j else moment * (1 - SHRINKAGE))
        require(row[i] > 0, "Zero variance in a non-reserve allocation window")
        matrix.append(row)
    return matrix


def _parity(cov, sigma):
    # In volatility units x, equal contributions solve x_i * (R x)_i = 1.
    # R is positive definite from diagonal shrinkage. Use the positive root
    # of each coordinate's quadratic, then undo volatility scaling once.
    corr = [[v / (sigma[i] * sigma[j]) for j, v in enumerate(row)]
            for i, row in enumerate(cov)]
    x = [D(1)] * len(sigma)
    for _ in range(500):
        for i, row in enumerate(corr):
            b = sum(v * x[j] for j, v in enumerate(row) if i != j)
            x[i] = ((b * b + 4).sqrt() - b) / 2
        if max(abs(xi * _dot(row, x) - 1) for xi, row in zip(x, corr, strict=True)) <= D("1e-24"):
            return [v / sd for v, sd in zip(x, sigma, strict=True)]
    raise ValueError("Allocation risk parity failed to converge")


def _balance(values, total):
    rounded = [v.quantize(_GRID) for v in values]
    largest = max(range(len(values)), key=values.__getitem__)
    rounded[largest] += total - sum(rounded)
    return rounded


def _fit(symbols, columns):
    cov = _covariance(columns)
    sigma = [row[i].sqrt() for i, row in enumerate(cov)]
    ratios = dict(equal=[D(1)] * len(symbols), inverse=[1 / sd for sd in sigma],
                  parity=_parity(cov, sigma))
    weights, shares = {}, {}
    for method, relative in ratios.items():
        factor = (1 - RESERVE) / sum(relative)
        target = _balance([v * factor for v in relative], 1 - RESERVE)
        require(min(target) > 0, "Allocation too small for the accounting grid")
        mandate = dict(zip(symbols, target, strict=True), BIL=RESERVE)
        ordered_weights(mandate)
        # Variance shares use actual rounded targets. A diversifying asset
        # can have a negative marginal contribution outside the parity fit.
        effects = [v * _dot(row, target) for v, row in zip(target, cov, strict=True)]
        variance = sum(effects)
        require(variance > 0, "Invalid fitted sleeve variance")
        risk = _balance([v / variance for v in effects], D(1))
        if method == "parity":
            require(max(abs(v - D(1) / len(target)) for v in risk) <= D("1e-10"),
                    "Unequal fitted contributions after weight rounding")
        weights[method] = {s: format(v, "f") for s, v in mandate.items()}
        shares[method] = {s: format(v, "f") for s, v in zip(symbols, risk, strict=True)}
    return weights, shares


def decisions(panel):
    """Prepare 72 January 2020–December 2025 close orders with a fixed BIL reserve.

    Start identifies the first earned return date. Signal is the last included
    close. The next session's return is excluded, including for the first order.
    """
    require(isinstance(panel, dict) and {"BIL", "SPY"} <= panel.keys() and len(panel) >= 3
            and all(isinstance(s, str) and s and s == s.strip() for s in panel),
            "Expected SPY, BIL and at least one further ETF")
    days = strategy_walk.sessions()
    symbols = sorted(set(panel) - {"BIL"})
    for rows in panel.values():
        research_engine.validate_rows(rows)
        require([r["date"] for r in rows] == days, "Incomplete multi-asset calendar")
    orders = []
    with localcontext(Context(prec=80)):
        for i, fill in enumerate(days):
            if fill < "2020-01-01" or fill[:7] == days[i-1][:7]:
                continue
            require(i > LOOKBACK, "Insufficient multi-asset history")
            columns = [[D(r["total_return"]) for r in panel[s][i-LOOKBACK:i]] for s in symbols]
            weights, shares = _fit(symbols, columns)
            orders.append(dict(start=days[i-LOOKBACK], signal_date=days[i-1], fill_date=fill,
                               weights=weights, risk_shares=shares))
    require(len(orders) == 72, "Expected 72 monthly multi-asset decisions")
    return orders
