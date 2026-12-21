"""P56.4. Rebuild monthly positions and all six accounts from ex-date terms."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from math import prod
from itertools import accumulate, groupby
from quantlab.codec import digest, json_bytes

from quantlab.calendar import xnys
from quantlab.explore_audit import _invest, _match, _positive
from quantlab.historian import require


def _reconstruct(rows, days, symbol):
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete momentum history")
    factors, index = [], D(1)
    for i, (row, day) in enumerate(zip(rows, days, strict=True)):
        where = f"{symbol} {day}"
        require(isinstance(row, dict) and row.get("date") == day, f"{where}: calendar mismatch")
        close = Fraction(_positive(row.get("close"), where))
        if i:
            split = Fraction(_positive(row.get("split"), where))
            cash = Fraction(row["cash"])
            require(cash >= 0, f"{where}: negative distribution")
            factor = split * (close + cash) / previous
            factors.append(factor)
            growth = D(factor.numerator) / factor.denominator
            # Source fractions use .50g, which switches to scientific notation
            # for small returns. Ledger strings have a different canonical form.
            published = row.get("total_return")
            require(isinstance(published, str) and 0 < len(published) <= 100,
                    f"{where}: invalid published return")
            value = D(published)
            require(value.is_finite() and -150 <= value.adjusted() <= 100,
                    f"{where}: invalid return magnitude")
            _match(str(value), growth - 1, f"{where} return")
            index *= growth
        else:
            require(all(row.get(k) is None for k in ("split", "cash", "total_return")),
                    f"{where}: invalid opening terms")
        _match(row.get("total_index"), index, f"{where} index")
        previous = close
    return factors


def _check(rows, label, rate, weights, panel, growth, timeline):
    require(isinstance(rows, list) and len(rows) == len(timeline), f"{label}: ledger length")
    holdings = dict.fromkeys(panel, D(0))
    peak = previous = D(10000)
    for j, ((i, day, close_utc), row) in enumerate(zip(timeline, rows, strict=True)):
        marked = {s: holdings[s] * growth[s][i - 1] for s in panel}
        gross = sum(marked.values()) if j else previous
        if day in weights:
            holdings = _invest(gross, marked, weights[day], rate)
            action = "rebalance" if j else "entry"
        else:
            holdings, action = marked, "hold"
        net = sum(holdings.values())
        peak = max(peak, net)
        sleeves = {s: dict(close=D(panel[s][i]["close"]), total_index=D(panel[s][i]["total_index"]),
                           marked_usd=marked[s], trade_usd=value - marked[s], after_usd=value,
                           weight=value / net) for s, value in holdings.items()}
        traded = sum(abs(v["trade_usd"]) for v in sleeves.values())
        expected = dict(date=day, close_utc=close_utc, action=action, sleeves=sleeves,
                        gross_return=gross / previous - 1, net_return=net / previous - 1,
                        wealth_before_costs_usd=gross, wealth_usd=net, cost_usd=rate * traded,
                        fees_usd=rate * traded, slippage_usd=D(0), traded_usd=traded,
                        turnover=traded / gross, drawdown=1 - net / peak)
        _match(row, expected, f"{label} {day}")
        previous = net


def verify(panel, symbol, targets, accounts):
    """Check exact trailing growth signs and daily dollar accounting without the simulator."""
    require(isinstance(symbol, str) and symbol and symbol != "BIL" and isinstance(panel, dict)
            and panel.keys() == {symbol, "BIL"}, "Incorrect momentum symbols")
    require(isinstance(accounts, dict) and accounts.keys() == {"5", "15"}, "Incorrect fee cases")
    start, end = date(2015, 12, 31), date(2025, 12, 31)
    calendar = xnys(start, end)
    stamps = calendar.sessions_in_range(start, end)
    days = [stamp.date().isoformat() for stamp in stamps]
    timeline = [(i, day, calendar.session_close(stamps[i]).isoformat())
                for i, day in enumerate(days) if day >= "2017-01-01"]
    with localcontext(Context(prec=90)):
        factors = {s: _reconstruct(rows, days, s) for s, rows in panel.items()}
        # factors[k] ends at close k+1. Exclude the fill day's return.
        expected = {day: D(".8") if prod(factors[symbol][i-253:i-1]) > 1 else D(0)
                    for i, day, _ in timeline if days[i-1][:7] != day[:7]}
        require(isinstance(targets, dict) and all(isinstance(t, D) and t.is_finite()
                for t in targets.values()) and targets == expected, "Incorrect momentum targets")
        growth = {s: [D(f.numerator) / f.denominator for f in series] for s, series in factors.items()}
        fixed = {symbol: D(".8"), "BIL": D(".2")}
        plans = dict(strategy={day: {symbol: w, "BIL": 1-w} for day, w in expected.items()},
                     benchmark={min(expected): fixed}, monthly=dict.fromkeys(expected, fixed))
        for fee, cases in accounts.items():
            require(isinstance(cases, dict) and cases.keys() == plans.keys(), "Incorrect control cases")
            for name, weights in plans.items():
                _check(cases[name], f"{fee}bp {name}", D(fee) / 10000, weights, panel, growth, timeline)


def verify_summary(symbol, accounts, summary):
    """Compound net returns independently of the report's marked wealth series."""
    require(summary.keys() == accounts.keys(), "Changed fee grid")
    with localcontext(Context(prec=80)):
        for fee, cases in accounts.items():
            require(summary[fee].keys() == cases.keys(), "Changed comparison grid")
            for label, rows in cases.items():
                factors = [1 + D(r["net_return"]) for r in rows]
                path = list(accumulate(factors, lambda a, b: a*b, initial=D(1)))
                loss = max(1 - x/p for x, p in zip(path, accumulate(path, max)))
                elapsed = (date.fromisoformat(rows[-1]["date"]) - date.fromisoformat(rows[0]["date"])).days
                annual = {year: prod(1 + D(r["net_return"]) for r in group) - 1
                          for year, group in groupby(rows, lambda r: r["date"][:4])}
                weight = sum(D(r["sleeves"][symbol]["after_usd"]) / D(r["wealth_usd"]) for r in rows[:-1])
                expected = dict(ledger_sha256=digest(json_bytes(rows)), ending_wealth_usd=10000*path[-1],
                                total_return=path[-1]-1, cagr=(path[-1].ln()*D("365.25")/elapsed).exp()-1,
                                max_drawdown=loss, mean_weight=weight/(len(rows)-1), years=annual,
                                turnover=sum(D(r["traded_usd"])/D(r["wealth_before_costs_usd"]) for r in rows),
                                cost_usd=sum(D(r["traded_usd"]) for r in rows)*D(fee)/10000)
                _match(summary[fee][label], expected, f"{symbol} {fee}bp {label} summary")
