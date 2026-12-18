"""P25.3 independent reconciliation and matched risk statistics for each ETF/BIL pair."""

from datetime import date
from decimal import Context, Decimal as D, localcontext

from quantlab import forecast_model, research_engine, strategy_walk, transfer_evidence, transfer_forecast
from quantlab.diagnostics import drawdown_detail
from quantlab.historian import require


def _risk(days, rows):
    # Entry costs count against starting capital, but entry is not a daily holding interval.
    path = [D(10000), *(D(row["wealth_usd"]) for row in rows)]
    elapsed = (days[-1] - days[0]).days
    returns = [D(row["net_return"]) for row in rows[1:]]
    episode = drawdown_detail(["initial_cash", *days], path)
    return dict(cagr=str((path[-1] / path[0]) ** (D("365.25") / elapsed) - 1),
                volatility=str(research_engine._volatility(returns)),
                **{field: str(episode[field]) if episode and episode[field] else None
                   for field in ("peak", "trough", "recovery")})


def evaluate(panel, symbol, predictions, slip, ledgers):
    """Verify twelve daily ledgers at one cost and return flat, P24-compatible summaries."""
    require(symbol in transfer_forecast.SYMBOLS and isinstance(panel, dict) and set(panel) == {symbol, "BIL"},
            "Expected a transfer ETF and BIL")
    require(slip in ("0", "10"), "Expected 0 or 10 bp extra slippage")
    days = strategy_walk.sessions()
    slots = strategy_walk.schedule(days, "volatility")
    require(predictions == forecast_model.predict(panel, slots, symbol=symbol), "Incorrect allocation forecasts")
    for series in panel.values():
        research_engine.validate_rows(series)

    fills = [s["fill_date"] for s in slots]
    start = days.index(fills[0])
    dates = days[start:]
    require(len(dates) >= 3, "Expected at least two daily holding intervals")
    sessions = [date.fromisoformat(day) for day in dates]
    active = {s: series[start:] for s, series in panel.items()}
    config = dict(starting_cash_usd="10000", fee_bp="5", slippage_bp=slip)
    results = {}
    with localcontext(Context(prec=80)):
        orders = {key: {p["fill_date"]: D(p[key + "_weight"]) for p in predictions}
                  for key in ("baseline", "ewma")}
        orders["passive"] = {fills[0]: D(".8")}
        for percent in range(0, 81, 10):
            orders[f"fixed_{percent}"] = dict.fromkeys(fills, D(percent) / 100)
        require(isinstance(ledgers, dict) and ledgers.keys() == orders.keys(),
                "Expected all twelve allocation ledgers")

        for key, targets in orders.items():
            rows = ledgers[key]
            require(isinstance(rows, list) and len(rows) == len(dates), "Incomplete allocation calendar")
            # Independently supply the mandate. The raw-close audit verifies both sleeves,
            # ex-date actions, post-cost balances, individual fees and slippage on every date.
            weights = {day: {symbol: w, "BIL": 1 - w} for day, w in targets.items()}
            spec = dict(weights=weights[fills[0]], frequency="buy_and_hold")
            research_engine._audit_ledger(active, config, spec, rows, fill_weights=weights)
            account = transfer_evidence._account(symbol, key, slip, rows, dates)
            summary = {k: v for k, v in account["summary"].items() if k not in ("start", "through")}
            with localcontext(Context(prec=50)):
                risk = _risk(sessions, rows)
            results[key] = dict(ledger_sha256=account["ledger_sha256"], **summary, **risk)
    return results
