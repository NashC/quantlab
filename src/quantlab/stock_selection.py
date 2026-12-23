"""Trailing economic momentum and traded-value screening at one decision close."""

from decimal import Decimal
from fractions import Fraction

from quantlab.historian import require


def select(paths, dollars, *, lookback, top, min_dollar_volume):
    """Return up to top qualifying tickers, strongest first, breaking ties alphabetically.

    Callers supply aligned, consecutive sessions through the decision close for
    every eligible security. A lookback of N measures N total-return intervals
    using N+1 wealth observations. The liquidity mean uses the final N sessions
    of actual USD traded value. A failed screen yields fewer holdings, possibly
    none. Missing or invalid observations invalidate the entire decision.
    """
    require(type(lookback) is int and lookback > 0 and type(top) is int and top > 0,
            "Expected positive integer lookback and portfolio size")
    require((type(min_dollar_volume) is int or
             (type(min_dollar_volume) is Decimal and min_dollar_volume.is_finite()))
            and min_dollar_volume >= 0, "Invalid dollar volume threshold")
    require(isinstance(paths, dict) and paths and isinstance(dollars, dict)
            and paths.keys() == dollars.keys(), "Expected matching nonempty ticker panels")

    required = Fraction(min_dollar_volume) * lookback
    length = None
    ranked = []
    for ticker, wealth in paths.items():
        require(type(ticker) is str and ticker and ticker.strip() == ticker,
                "Invalid ticker")
        traded = dollars[ticker]
        require(isinstance(wealth, list) and isinstance(traded, list)
                and len(wealth) == len(traded) and len(wealth) > lookback
                and (length is None or len(wealth) == length),
                f"Incomplete or misaligned history for {ticker}")
        length = len(wealth)
        require(all(type(x) is Decimal and x.is_finite() and x > 0
                    for series in (wealth, traded) for x in series),
                f"Invalid wealth or traded value for {ticker}")

        # Exact ratios prevent ambient Decimal precision from creating a false
        # momentum tie or rounding a near miss up to the liquidity threshold.
        if sum(map(Fraction, traded[-lookback:])) >= required:
            growth = Fraction(wealth[-1]) / Fraction(wealth[-lookback-1])
            ranked.append((-growth, ticker))
    return [ticker for _, ticker in sorted(ranked)[:top]]
