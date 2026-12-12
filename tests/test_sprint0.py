"""Checks for the Sprint 0 specification and independent reference inputs."""

import csv
import tomllib
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import exchange_calendars

from quantlab.contracts import SCHEMA_VERSION, DataKind, Stage
from quantlab.spec import load_evaluation_settings

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SPEC_PATH = ROOT / "specs" / "trend-v1.toml"


class SprintZeroTest(unittest.TestCase):
    def test_spec_keeps_the_two_scoring_windows_separate(self) -> None:
        with SPEC_PATH.open("rb") as source:
            spec = tomllib.load(source)

        self.assertEqual(spec["schema_version"], SCHEMA_VERSION)
        self.assertEqual(spec["status"], "draft")
        development = spec["windows"]["development"]
        evaluation = spec["windows"]["frozen_historical"]
        self.assertEqual(development["last_mark_session"], date(2015, 12, 31))
        self.assertEqual(evaluation["first_signal_session"], development["last_mark_session"])
        self.assertEqual(evaluation["first_fill_session"], date(2016, 1, 4))

        calendar = exchange_calendars.get_calendar("XNYS", start="2007-01-01", end="2026-01-05")
        for stage, window in ((Stage.EXPLORATORY, development), (Stage.FROZEN_HISTORICAL, evaluation)):
            with self.subTest(stage=stage):
                settings = load_evaluation_settings(SPEC_PATH, stage)
                self.assertEqual(settings.first_fill_session, window["first_fill_session"])
                self.assertEqual(settings.last_mark_session, window["last_mark_session"])
                self.assertEqual(settings.passive_spy_weight, Decimal("0.8"))
                first_signal = window["first_signal_session"]
                self.assertEqual(calendar.next_session(first_signal).date(), settings.first_fill_session)
                spy_warmup = calendar.sessions_in_range(window["start_by_symbol"]["SPY"], first_signal)
                self.assertGreaterEqual(len(spy_warmup), max(spec["diagnostics"]["lookback_stress_sessions"]))

    def test_loader_rejects_unsupported_execution_settings(self) -> None:
        draft = SPEC_PATH.read_text()
        changes = (
            ("mark_before_trade = true", "mark_before_trade = false", "mark-before-trade"),
            ("SPY = 80, BIL = 20", "SPY = 70, BIL = 30", "80% SPY"),
            ("first_fill_session = 2008-01-07", "first_fill_session = 2008-01-04", "signal < first fill"),
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "spec.toml"
            for old, new, message in changes:
                with self.subTest(setting=old):
                    self.assertIn(old, draft)
                    path.write_text(draft.replace(old, new, 1))
                    with self.assertRaisesRegex(ValueError, message):
                        load_evaluation_settings(path, Stage.EXPLORATORY)

    def test_reference_bundle_has_matching_exchange_sessions_and_fill_boundaries(self) -> None:
        with (FIXTURES / "accounting-case.toml").open("rb") as source:
            case = tomllib.load(source)
        self.assertEqual(case["schema_version"], SCHEMA_VERSION)
        self.assertEqual(case["data_kind"], DataKind.SYNTHETIC)

        calendar = exchange_calendars.get_calendar("XNYS", start="2026-12-01", end="2027-01-05")
        with (FIXTURES / case["bars"]).open(newline="") as source:
            rows = list(csv.DictReader(source))
        keys = [(row["session"], row["symbol"]) for row in rows]
        self.assertEqual(keys, sorted(set(keys)))
        sessions = calendar.sessions_in_range(keys[0][0], keys[-1][0])
        expected_keys = [(day.date().isoformat(), symbol) for day in sessions for symbol in ("BIL", "SPY")]
        self.assertEqual(keys, expected_keys)
        for row in rows:
            self.assertEqual(datetime.fromisoformat(row["close_utc"]), calendar.session_close(row["session"]))
        for decision in case["decisions"]:
            signal_close = calendar.session_close(decision["signal_session"])
            fill_close = calendar.session_close(decision["fill_session"])
            self.assertLess(signal_close, decision["cutoff_utc"])
            self.assertLess(decision["cutoff_utc"], fill_close)
            self.assertEqual(calendar.next_session(decision["signal_session"]).date(), decision["fill_session"])
        self.assertEqual(calendar.session_close("2026-12-24"), datetime.fromisoformat("2026-12-24T18:00:00Z"))
        self.assertEqual(calendar.next_session("2026-12-24").date(), date(2026, 12, 28))

    def test_hand_accounting_reference(self) -> None:
        with (FIXTURES / "accounting-case.toml").open("rb") as source:
            case = tomllib.load(source)
        with (FIXTURES / case["bars"]).open(newline="") as source:
            bars = {
                (row["symbol"], date.fromisoformat(row["session"])): row
                for row in csv.DictReader(source)
            }
        entry, switch = case["decisions"]
        distribution, split = case["actions"]
        last_mark = case["last_mark_session"]
        starting_cash = Decimal(case["starting_cash_usd"])
        fee = Decimal(case["fee_basis_points_per_leg"]) / 10000

        def price(symbol: str, session: date, field: str = "adjusted_close") -> Decimal:
            return Decimal(bars[symbol, session][field])

        raw_entry = price(entry["target"], entry["fill_session"], "raw_close")
        raw_distribution = price(distribution["symbol"], distribution["session"], "raw_close")
        raw_split = price(split["symbol"], split["session"], "raw_close")
        self.assertEqual(raw_entry - raw_distribution, Decimal(distribution["amount_usd_per_share"]))
        self.assertEqual(raw_distribution / raw_split, Decimal(split["new_shares_per_old_share"]))

        expected = case["expected"]
        entry_value = starting_cash / (1 + fee)
        self.assertEqual(entry_value, Decimal(expected["entry_exposure_usd"]))
        entry_adjusted = price(entry["target"], entry["fill_session"])
        self.assertEqual(
            entry_value * price(distribution["symbol"], distribution["session"]) / entry_adjusted,
            Decimal(expected["wealth_after_distribution_usd"]),
        )
        self.assertEqual(
            entry_value * price(split["symbol"], split["session"]) / entry_adjusted,
            Decimal(expected["wealth_after_split_usd"]),
        )

        pre_switch_value = entry_value * price(entry["target"], switch["fill_session"]) / entry_adjusted
        proceeds = pre_switch_value * (1 - fee)
        self.assertEqual(proceeds, Decimal(expected["sale_proceeds_after_fee_usd"]))
        reentry = proceeds / (1 + fee)
        tolerance = Decimal(expected["absolute_tolerance_usd"])
        self.assertAlmostEqual(reentry, Decimal(expected["switch_exposure_usd"]), delta=tolerance)
        ending_wealth = reentry * price(switch["target"], last_mark) / price(switch["target"], switch["fill_session"])
        self.assertAlmostEqual(ending_wealth, Decimal(expected["ending_wealth_usd"]), delta=tolerance)

        with_early_fill = reentry * price(switch["target"], last_mark) / price(switch["target"], switch["signal_session"])
        self.assertGreater(abs(with_early_fill - ending_wealth), Decimal(10))
        with_double_dividend = ending_wealth * (1 + Decimal(distribution["amount_usd_per_share"]) / raw_entry)
        self.assertGreater(with_double_dividend - ending_wealth, Decimal(2))

        spy_ending_wealth = entry_value * price("SPY", last_mark) / price("SPY", entry["fill_session"])
        bil_ending_wealth = entry_value * price("BIL", last_mark) / price("BIL", entry["fill_session"])
        mix_ending_wealth = Decimal("0.8") * spy_ending_wealth + Decimal("0.2") * bil_ending_wealth
        self.assertAlmostEqual(spy_ending_wealth, Decimal(expected["passive_spy_ending_wealth_usd"]), delta=tolerance)
        self.assertAlmostEqual(mix_ending_wealth, Decimal(expected["passive_80_20_ending_wealth_usd"]), delta=tolerance)
