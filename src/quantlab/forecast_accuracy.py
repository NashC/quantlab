"""P22 retrospective accuracy of paired volatility forecasts."""

from decimal import Context, Decimal as D, localcontext
from itertools import groupby, pairwise
from statistics import variance

from quantlab import research_engine, strategy_walk
from quantlab.historian import require


def _validate(panel, predictions, days, symbol):
    fills = strategy_walk.schedule(days, "volatility")
    require(len(predictions) == len(fills) >= 2, "Expected all monthly forecasts including the final fill")
    for prediction, slot in zip(predictions, fills, strict=True):
        require(all(prediction.get(key) == day for key, day in slot.items()), "Incorrect forecast timing")
        for key in ("baseline_vol", "ewma_vol"):
            require(research_engine._amount(prediction.get(key), computed=True) >= 0, "Negative volatility forecast")

    require(symbol != "BIL" and set(panel) == {symbol, "BIL"}, f"Expected a {symbol}/BIL panel")
    for rows in panel.values():
        require([r.get("date") for r in rows] == days, "Incomplete forecast sessions")
        # Independently check both daily returns and index ratios against
        # raw closes, splits and ex-date cash before measuring dispersion.
        research_engine.validate_rows(rows)


def _window(prediction, next_fill, held):
    # The incoming holdings earn their first return one session after the
    # fill. The next fill's closing return still belongs to this window.
    returns = [D(row["total_return"]) for row in held]
    require(len(returns) >= 2, "Realized volatility needs at least two daily returns")
    realized = (variance(returns) * 252).sqrt()
    result = dict(signal_date=prediction["signal_date"], fill_date=prediction["fill_date"],
                  next_fill_date=next_fill, return_count=len(returns), realized_vol=str(realized))
    for model in ("baseline", "ewma"):
        forecast = prediction[f"{model}_vol"]
        error = D(forecast) - realized
        result[f"{model}_vol"] = forecast
        result[f"{model}_error"] = str(error)
        result[f"{model}_abs_error"] = str(abs(error))
    result["abs_error_diff"] = str(D(result["ewma_abs_error"]) - D(result["baseline_abs_error"]))
    return result


def _paired(windows):
    return dict(window_count=len(windows),
                mae_diff=str(sum(D(w["abs_error_diff"]) for w in windows) / len(windows)))


def _summary(windows):
    result = _paired(windows)
    for model in ("baseline", "ewma"):
        errors = [D(w[f"{model}_abs_error"]) for w in windows]
        result[f"{model}_mae"] = str(sum(errors) / len(errors))
        result[f"{model}_rmse"] = str((sum(e * e for e in errors) / len(errors)).sqrt())
    differences = [D(w["abs_error_diff"]) for w in windows]
    result.update(ewma_wins=sum(d < 0 for d in differences), ties=differences.count(0),
                  baseline_wins=sum(d > 0 for d in differences))
    return result


def evaluate(panel, predictions, *, symbol="SPY"):
    """Give each completed fill-to-fill period equal weight, grouped by entry year.

    Errors are forecast minus realized annualized volatility in fractional
    units. Negative paired differences mean lower EWMA absolute error.
    Year omissions summarize the same forecasts without refitting.
    """
    days = strategy_walk.sessions()
    _validate(panel, predictions, days, symbol)
    positions = {day: i for i, day in enumerate(days)}
    with localcontext(Context(prec=50)):
        windows = []
        for current, following in pairwise(predictions):
            start = positions[current["fill_date"]]
            end = positions[following["fill_date"]]
            windows.append(_window(current, following["fill_date"], panel[symbol][start + 1:end + 1]))
        by_year = {}
        omissions = {}
        for year, group in groupby(windows, lambda w: w["fill_date"][:4]):
            by_year[year] = _summary(list(group))
            kept = [w for w in windows if w["fill_date"][:4] != year]
            if kept:
                omissions[year] = _paired(kept)
        return dict(forecast_count=len(predictions), completed_count=len(windows),
                    excluded_fill_date=predictions[-1]["fill_date"], windows=windows,
                    overall=_summary(windows), by_fill_year=by_year, leave_one_year_out=omissions)
