"""Structural and sampled corporate-action checks before evaluation."""

from datetime import date
from decimal import Decimal, localcontext

from exchange_calendars.exchange_calendar import ExchangeCalendar

from quantlab.contracts import SessionBar


def validate_bar(bar: SessionBar, *, fractional=False) -> None:
    values = (
        bar.raw_open, bar.raw_high, bar.raw_low, bar.raw_close, bar.raw_volume_shares, bar.adjusted_close,
    )
    if any(not value.is_finite() or value <= 0 for value in values):
        raise ValueError(f"Expected finite positive prices and share volume for {bar.symbol} on {bar.session}")
    if not (
        bar.raw_low <= min(bar.raw_open, bar.raw_close)
        <= max(bar.raw_open, bar.raw_close) <= bar.raw_high
    ):
        raise ValueError(f"Inconsistent OHLC for {bar.symbol} on {bar.session}")
    if not fractional and bar.raw_volume_shares != bar.raw_volume_shares.to_integral_value():
        raise ValueError(f"Expected whole as-traded shares for {bar.symbol} on {bar.session}")


def validate_coverage(
    bars: tuple[SessionBar, ...], calendar: ExchangeCalendar, starts: dict[str, date], end: date,
) -> None:
    for symbol, start in starts.items():
        expected = [session.date() for session in calendar.sessions_in_range(start, end)]
        observed = [bar.session for bar in bars if bar.symbol == symbol]
        if observed != expected:
            observed_days = set(observed)
            missing = next((day for day in expected if day not in observed_days), None)
            raise ValueError(f"{symbol} does not cover every regular session through {end}; first missing: {missing}")


def validate_actions(bars: tuple[SessionBar, ...], samples: list[dict]) -> list[dict]:
    """Check one documented distribution per fund and flag large unexplained factor jumps."""
    series: dict[str, list[SessionBar]] = {"SPY": [], "BIL": []}
    for bar in bars:
        series[bar.symbol].append(bar)

    samples_by_key = {}
    for sample in samples:
        key = sample["symbol"], sample["session"]
        if key in samples_by_key or not isinstance(sample["source"], str) or not sample["source"].strip():
            raise ValueError("Each action sample needs a unique symbol, session and issuer source")
        samples_by_key[key] = sample

    distributions = set()
    checks = []
    tolerance = Decimal("0.0001")
    with localcontext(prec=50):
        for symbol, rows in series.items():
            for prev, bar in zip(rows, rows[1:]):
                sample = samples_by_key.pop((symbol, bar.session), None)
                ratio = prev.adjusted_close * bar.raw_close / (prev.raw_close * bar.adjusted_close)
                if sample is None:
                    if not Decimal("0.9") <= ratio <= Decimal("1.1"):
                        raise ValueError(f"Unexplained adjustment factor jump for {symbol} on {bar.session}")
                    continue
                value = Decimal(sample["value"])
                if not value.is_finite() or value <= 0:
                    raise ValueError(f"Invalid action sample for {symbol} on {bar.session}")
                if sample["kind"] == "distribution":
                    expected = 1 - value / prev.raw_close
                    distributions.add(symbol)
                elif sample["kind"] == "split":
                    expected = 1 / value
                else:
                    raise ValueError("Action samples must be distributions or splits")
                if expected <= 0 or abs(ratio / expected - 1) > tolerance:
                    raise ValueError(f"Adjustment factor does not match the action for {symbol} on {bar.session}")
                checks.append({
                    "symbol": symbol, "session": bar.session, "kind": sample["kind"],
                    "expected_prior_to_current_factor": expected, "observed_prior_to_current_factor": ratio,
                    "relative_tolerance": tolerance,
                    "previous_raw_source": prev.raw_source, "previous_adjusted_source": prev.adjusted_source,
                    "action_raw_source": bar.raw_source, "action_adjusted_source": bar.adjusted_source,
                })
    if samples_by_key or distributions != set(series):
        raise ValueError("Provide an in-window issuer distribution sample with a prior bar for SPY and BIL")
    return checks
