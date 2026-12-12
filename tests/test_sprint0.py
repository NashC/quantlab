"""Checks for the Sprint 0 specification and independent reference inputs."""

import csv
import tomllib
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import exchange_calendars

from quantlab.contracts import SCHEMA_VERSION, DataKind

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


class SprintZeroTest(unittest.TestCase):
    def test_spec_keeps_the_two_scoring_windows_separate(self) -> None:
        with (ROOT / "specs" / "trend-v1.toml").open("rb") as source:
            spec = tomllib.load(source)

        self.assertEqual(spec["schema_version"], SCHEMA_VERSION)
        self.assertEqual(spec["status"], "draft")
        development = spec["windows"]["development"]
        evaluation = spec["windows"]["frozen_historical"]
        self.assertEqual(development["last_mark_session"], date(2015, 12, 31))
        self.assertEqual(evaluation["first_signal_session"], development["last_mark_session"])
        self.assertEqual(evaluation["first_fill_session"], date(2016, 1, 4))
        self.assertEqual(sum(spec["benchmarks"]["buy_hold_80_20"].values()), 100)

    def test_reference_bundle_has_matching_exchange_sessions_and_fill_boundaries(self) -> None:
        with (FIXTURES / "accounting-case.toml").open("rb") as source:
            case = tomllib.load(source)
        self.assertEqual(case["schema_version"], SCHEMA_VERSION)
        self.assertEqual(case["data_kind"], DataKind.SYNTHETIC)

        calendar = exchange_calendars.get_calendar("XNYS")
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

    def test_hand_accounting_reference(self) -> None:
        with (FIXTURES / "accounting-case.toml").open("rb") as source:
            case = tomllib.load(source)
        with (FIXTURES / case["bars"]).open(newline="") as source:
            prices = {
                (row["symbol"], row["session"]): Decimal(row["adjusted_close"])
                for row in csv.DictReader(source)
            }
        expected = case["expected"]
        entry = Decimal(expected["entry_exposure_usd"])
        self.assertEqual(entry + Decimal("0.05"), Decimal(case["starting_cash_usd"]))
        self.assertEqual(
            entry * prices["SPY", "2026-12-15"] / prices["SPY", "2026-12-14"],
            Decimal(expected["wealth_after_distribution_usd"]),
        )
        self.assertEqual(
            entry * prices["SPY", "2026-12-16"] / prices["SPY", "2026-12-14"],
            Decimal(expected["wealth_after_split_usd"]),
        )

        proceeds = entry - Decimal("0.05")
        self.assertEqual(proceeds, Decimal(expected["sale_proceeds_after_fee_usd"]))
        reentry = proceeds / Decimal("1.0005")
        tolerance = Decimal(expected["absolute_tolerance_usd"])
        self.assertAlmostEqual(reentry, Decimal(expected["switch_exposure_usd"]), delta=tolerance)
        ending_wealth = reentry * prices["BIL", "2026-12-22"] / prices["BIL", "2026-12-21"]
        self.assertAlmostEqual(ending_wealth, Decimal(expected["ending_wealth_usd"]), delta=tolerance)

        with_early_fill = reentry * prices["BIL", "2026-12-22"] / prices["BIL", "2026-12-18"]
        self.assertGreater(abs(with_early_fill - ending_wealth), Decimal(10))
