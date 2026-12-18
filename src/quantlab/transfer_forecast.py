"""P24.2 applies the fixed P22 forecasts and scoring to each asset paired with BIL."""

from quantlab import forecast_accuracy, forecast_audit, forecast_model
from quantlab.historian import require

SYMBOLS = ("SPY", "QQQ", "GLD", "EFA")


def evaluate(panel, symbol, slots):
    """Forecast at each precommitted month end, then audit complete holding periods."""
    require(symbol in SYMBOLS, "Unknown transfer symbol")
    predictions = forecast_model.predict(panel, slots, symbol=symbol)
    accuracy = forecast_accuracy.evaluate(panel, predictions, symbol=symbol)
    years = {str(y) for y in range(2017, 2026)}
    require(accuracy["forecast_count"] == len(predictions) == 108
            and accuracy["completed_count"] == len(accuracy["windows"]) == 107
            and set(accuracy["by_fill_year"]) == set(accuracy["leave_one_year_out"]) == years,
            "Incomplete transfer forecast diagnostics")
    forecast_audit.verify_accuracy(panel[symbol], predictions, accuracy)
    return dict(predictions=predictions, accuracy=accuracy)
