"""P57.4 · Independently check delayed orders, mark-to-market and exposure."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab.calendar import xnys
from quantlab.historian import require
from quantlab.momentum_verify import _check, _reconstruct


def _held(rows, symbol):
    # A position set at today's close earns tomorrow's return. The terminal mark
    # earns nothing. Recover weights from dollars, independently of the solver.
    return sum(D(r["sleeves"][symbol]["after_usd"]) / D(r["wealth_usd"])
               for r in rows[:-1]) / (len(rows) - 1)


def _weights(values):
    return isinstance(values, dict) and all(isinstance(w, D) and w.is_finite()
                                            and 0 <= w <= D(".8") for w in values.values())


def verify(panel, symbol, targets, fee, lag, orders, accounts):
    """Reconstruct every signal from raw terms and audit the three full ledgers."""
    require(isinstance(symbol, str) and symbol in ("SPY", "QQQ", "GLD", "EFA")
            and isinstance(panel, dict) and panel.keys() == {symbol, "BIL"}, "Invalid exposure panel")
    require(fee in ("5", "15") and type(lag) is int and lag in (0, 1, 5), "Invalid fee or delay")
    require(isinstance(orders, dict) and isinstance(accounts, dict)
            and orders.keys() == accounts.keys() == {"strategy", "monthly", "matched"},
            "Invalid exposure controls")
    start, end = date(2015, 12, 31), date(2025, 12, 31)
    calendar = xnys(start, end)
    stamps = calendar.sessions_in_range(start, end)
    days = [stamp.date().isoformat() for stamp in stamps]
    timeline = [(i, day, calendar.session_close(stamps[i]).isoformat())
                for i, day in enumerate(days) if day >= "2017-01-01"]
    with localcontext(Context(prec=90)):
        factors = {s: _reconstruct(rows, days, s) for s, rows in panel.items()}
        signals, delayed = {}, {}
        for i, day, _ in timeline:
            if days[i-1][:7] != day[:7]:
                # Prior month end fixes the order, even when execution is delayed.
                w = D(".8") if prod(factors[symbol][i-253:i-1]) > 1 else D(0)
                signals[day] = w
                delayed[days[i+lag] if delayed else day] = w
        require(_weights(targets) and targets == signals, "Invalid original momentum signals")
        require(all(_weights(v) and v.keys() == delayed.keys() for v in orders.values()),
                "Unexpected delayed fill schedule or weight")
        require(orders["strategy"] == delayed and orders["monthly"] == dict.fromkeys(delayed, D(".8"))
                and len(set(orders["matched"].values())) == 1, "Incorrect exposure orders")
        growth = {s: [D(f.numerator) / f.denominator for f in series] for s, series in factors.items()}
        for name, schedule in orders.items():
            weights = {day: {symbol: w, "BIL": 1-w} for day, w in schedule.items()}
            _check(accounts[name], f"{symbol} {fee}bp lag {lag} {name}", D(fee)/10000,
                   weights, panel, growth, timeline)
        gap = _held(accounts["matched"], symbol) - _held(accounts["strategy"], symbol)
        require(abs(gap) <= D("1e-10"), "Realized ETF exposure mismatch")


def verify_attribution(accounts, attribution):
    """Recover the decomposition directly from daily net factors, without summaries."""
    from quantlab.explore_audit import _match

    with localcontext(Context(prec=80)):
        gains, volatility = {}, {}
        for name, rows in accounts.items():
            annual = gains[name] = {}
            returns = [D(r["net_return"]) for r in rows]
            for row, value in zip(rows, returns, strict=True):
                year = row["date"][:4]
                annual[year] = annual.get(year, D(1)) * (1 + value)
            n = len(returns)
            ss = sum(x*x for x in returns) - sum(returns)**2 / n
            volatility[name] = (252 * max(D(0), ss) / (n - 1)).sqrt()
        years = gains["strategy"].keys()
        require(all(g.keys() == years for g in gains.values()), "Different attribution calendars")
        ratios = {y: gains["strategy"][y] / gains["matched"][y] for y in years}
        excluded = {y: prod(v for k, v in ratios.items() if k != y).ln() for y in years}
        expected = dict(annual_volatility=volatility, omit_year_gap=excluded,
                        annual_log_gap={y: v.ln() for y, v in ratios.items()},
                        timing_log_gap=prod(ratios.values()).ln(),
                        exposure_log_gap=prod(gains["matched"][y]/gains["monthly"][y] for y in years).ln())
        _match(attribution, expected, "P57 attribution")
