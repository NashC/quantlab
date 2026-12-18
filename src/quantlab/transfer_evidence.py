"""P24.4 paired P22 review and P23 sensitivity checks for one fixed asset/BIL pair."""

from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab import diagnostic_audit, diagnostic_concentration, diagnostic_uncertainty, explore_forecast
from quantlab import strategy_walk, transfer_forecast
from quantlab.codec import digest, json_bytes
from quantlab.diagnostic_concentration import LOG_TIE
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def _account(symbol, key, slip, rows, dates):
    require([r["date"] for r in rows] == dates, "Incomplete transfer ledger dates")
    peak = previous = D(10000)
    weights = []
    for row in rows:
        sleeves = row["sleeves"]
        require(set(sleeves) == {symbol, "BIL"}, "Wrong transfer holdings")
        wealth = _ledger_number(row, "wealth_usd")
        require(wealth > 0, "Expected positive wealth")
        _same(wealth, previous * (1 + _ledger_number(row, "net_return")), "daily net wealth")
        peak = max(peak, wealth)
        _same(_ledger_number(row, "drawdown"), 1 - wealth / peak, "daily drawdown")
        traded = sum(abs(_ledger_number(s, "trade_usd")) for s in sleeves.values())
        _same(_ledger_number(row, "cost_usd"), traded * (5 + int(slip)) / 10000, "trading costs")
        before = previous * (1 + _ledger_number(row, "gross_return"))
        _same(_ledger_number(row, "turnover"), traded / before, "turnover")
        weights.append(_ledger_number(sleeves[symbol], "weight"))
        _same(weights[-1], _ledger_number(sleeves[symbol], "after_usd") / wealth, "asset weight")
        previous = wealth

    # Match P22 summary precision. The final close earns no subsequent return.
    with localcontext(Context(prec=50)):
        summary = dict(start=dates[0], through=dates[-1], ending_wealth_usd=str(wealth),
                       total_return=str(wealth / 10000 - 1),
                       max_drawdown=str(max(D(r["drawdown"]) for r in rows)),
                       turnover=str(sum(D(r["turnover"]) for r in rows)),
                       cost_usd=str(sum(D(r["cost_usd"]) for r in rows)),
                       mean_weight=str(sum(weights[:-1]) / (len(weights) - 1)))
    return dict(key=key, fee_bp="5", slippage_bp=slip, ledger_sha256=digest(json_bytes(rows)), summary=summary)


def _audit(concentration, paths, summaries):
    # Independently compound paired daily net returns, including both entry charges.
    monthly = {}
    for a, b in zip(paths["baseline"], paths["ewma"], strict=True):
        month = a["date"][:7]
        monthly[month] = monthly.get(month, D(1)) * (1 + D(b["net_return"])) / (1 + D(a["net_return"]))
    require([m["month"] for m in concentration["months"]] == list(monthly), "Wrong transfer months")
    for row in concentration["months"]:
        _same(D(row["log_relative"]).exp(), monthly[row["month"]], "monthly growth")
    low, high = (-LOG_TIE).exp(), LOG_TIE.exp()
    wins = sum(x > high for x in monthly.values())
    require(concentration["positive_months"] == wins
            and concentration["tied_months"] == sum(low <= x <= high for x in monthly.values()),
            "Inconsistent transfer outcome counts")
    ranked = sorted(monthly.values(), reverse=True)
    for field, count in (("relative_return", 0), ("without_top1", 1), ("without_top3", 3)):
        _same(concentration[field], prod(ranked[min(count, wins):]) - 1, field)
    _same(concentration["without_2020"], prod(v for m, v in monthly.items() if m[:4] != "2020") - 1,
          "omitted 2020")
    for name, episode in zip(paths, concentration["drawdowns"], strict=True):
        start, stop = diagnostic_audit._decline(name, paths[name], summaries[name], episode)
        for key, rows in paths.items():
            growth = prod(1 + D(r["net_return"]) for r in rows[start:stop])
            _same(episode[key + "_return"], growth - 1, "matched drawdown return")


def _pair(ledgers, slip, accounts):
    paths = {key: ledgers[key, slip] for key in ("baseline", "ewma")}
    summaries = {a["key"]: a["summary"] for a in accounts if a["slippage_bp"] == slip}
    concentration = diagnostic_concentration.evaluate(paths["baseline"], paths["ewma"])
    _audit(concentration, paths, summaries)
    logs = [D(row["log_relative"]) for row in concentration["months"]]
    growth = diagnostic_uncertainty.evaluate(logs, metric="growth", growth_tolerance=LOG_TIE)
    ratio = D(summaries["ewma"]["ending_wealth_usd"]) / D(summaries["baseline"]["ending_wealth_usd"])
    _same((1 + D(growth["estimate"])) ** 9, ratio, "annualized relative growth")
    return dict(cost_bp=5 + int(slip), concentration=concentration, growth=growth)


def evaluate(symbol, accuracy, ledgers):
    """Keep the P22 screen separate from the descriptive P23 resampling and omissions."""
    require(symbol in transfer_forecast.SYMBOLS, "Unknown transfer symbol")
    costs = ("0", "10")
    keys = [(k, s) for s in costs for k in ("baseline", "ewma", "passive")]
    require(set(ledgers) == set(keys), "Expected six transfer ledgers")
    days = strategy_walk.sessions()
    dates = [day for day in days if day >= "2017-01-01"]
    fills = [slot["fill_date"] for slot in strategy_walk.schedule(days, "volatility")]
    require([w["fill_date"] for w in accuracy["windows"]] == fills[:-1]
            and accuracy["excluded_fill_date"] == fills[-1], "Incorrect transfer accuracy calendar")
    with localcontext(Context(prec=80)):
        accounts = [_account(symbol, k, s, ledgers[k, s], dates) for k, s in keys]
        review = explore_forecast._review(accuracy, accounts)
        errors = [D(w["abs_error_diff"]) for w in accuracy["windows"]]
        mae = diagnostic_uncertainty.evaluate(errors, metric="mae")
        _same(mae["estimate"], D(accuracy["overall"]["mae_diff"]), "forecast MAE difference")
        pairs = [_pair(ledgers, slip, accounts) for slip in costs]
    return dict(accounts=accounts, mae=mae, pairs=pairs, review=review)
