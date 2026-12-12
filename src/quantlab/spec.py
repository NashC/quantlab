"""Read the historical evaluator's settings from a versioned research spec."""

import tomllib
from datetime import date
from decimal import Decimal
from pathlib import Path

from quantlab.contracts import SCHEMA_VERSION, EvaluationSettings, Stage


def load_evaluation_settings(path: Path, stage: Stage) -> EvaluationSettings:
    """Read execution settings for one historical window without registering a run."""
    with path.open("rb") as source:
        return evaluation_settings(tomllib.load(source, parse_float=Decimal), stage)


def evaluation_settings(spec: dict, stage: Stage) -> EvaluationSettings:
    if spec["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"Expected research spec schema {SCHEMA_VERSION}")
    stage = Stage(stage)
    window_name = {
        Stage.EXPLORATORY: "development",
        Stage.FROZEN_HISTORICAL: "frozen_historical",
    }.get(stage)
    if window_name is None:
        raise ValueError("Paper evaluation requires a recorded schedule and commitments")

    window = spec["windows"][window_name]
    first_signal = window["first_signal_session"]
    first_fill = window["first_fill_session"]
    last_mark = window["last_mark_session"]
    if any(type(session) is not date for session in (first_signal, first_fill, last_mark)):
        raise ValueError("Historical session boundaries must use TOML dates")
    if not first_signal < first_fill <= last_mark:
        raise ValueError("Expected signal < first fill <= last mark")

    rule = spec["rule"]
    accounting = spec["accounting"]
    signal_symbol = rule["signal_symbol"]
    defensive_symbol = rule["defensive_symbol"]
    if (signal_symbol, defensive_symbol) != ("SPY", "BIL") or set(spec["data"]["instruments"]) != {"SPY", "BIL"}:
        raise ValueError("This evaluator expects SPY as the signal and BIL as the defensive holding")
    if (rule["price_field"], rule["comparison"], rule["fill_price_field"]) != (
        "adjusted_close", "strictly_above_inclusive_mean", "raw_close",
    ):
        raise ValueError("Expected an adjusted-close trend signal and a raw-close fill proxy")
    if accounting["cash_return"] != 0 or accounting["mark_before_trade"] is not True:
        raise ValueError("Expected zero cash return and mark-before-trade accounting")
    if accounting["liquidate_final_positions"] is not False:
        raise ValueError("Expected a final mark without liquidation")

    benchmarks = spec["benchmarks"]
    if benchmarks["weights_are_percent_at_entry"] is not True or benchmarks["rebalance_after_entry"] is not False:
        raise ValueError("Expected one-time passive entries with weights expressed as percentages")
    if benchmarks["buy_hold_spy"] != {"SPY": 100, "BIL": 0}:
        raise ValueError("The SPY benchmark must start fully invested in SPY")
    mix = benchmarks["buy_hold_80_20"]
    if mix != {"SPY": 80, "BIL": 20}:
        raise ValueError("The 80/20 benchmark must start with 80% SPY and 20% BIL")
    spy_weight = Decimal(mix[signal_symbol]) / 100
    bil_weight = Decimal(mix[defensive_symbol]) / 100

    initial_cash = Decimal(accounting["starting_cash_usd"])
    fee_basis_points = Decimal(accounting["fee_basis_points_per_leg"])
    if not initial_cash.is_finite() or initial_cash <= 0:
        raise ValueError("Starting cash must be finite and positive")
    if not fee_basis_points.is_finite() or not 0 <= fee_basis_points < 10000:
        raise ValueError("Fee must be between 0 and 10,000 basis points per leg")
    lookback = rule["lookback_sessions"]
    if type(lookback) is not int or lookback < 1:
        raise ValueError("Lookback must be a positive whole number of sessions")

    return EvaluationSettings(
        experiment=spec["experiment"],
        stage=stage,
        first_fill_session=first_fill,
        last_mark_session=last_mark,
        signal_symbol=signal_symbol,
        defensive_symbol=defensive_symbol,
        lookback_sessions=lookback,
        starting_cash_usd=initial_cash,
        fee_basis_points_per_leg=fee_basis_points,
        passive_spy_weight=spy_weight,
        passive_bil_weight=bil_weight,
    )
