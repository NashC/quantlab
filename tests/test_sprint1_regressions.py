"""Accounting, signal and archive invariants for Sprint 1."""

import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from quantlab.calendar import weekly_schedule, xnys
from quantlab.cli import _registered_settings
from quantlab.contracts import DataKind, Portfolio, Stage
from quantlab.evaluate import evaluate
from quantlab.fixture import load_fixture
from quantlab.records import attempt, list_runs, publish
from quantlab.signal import trend_decisions

FIXTURES = Path(__file__).parent / "fixtures"


def hand_case():
    return load_fixture({
        name: (FIXTURES / name).read_bytes() for name in ("accounting-bars.csv", "accounting-case.toml")
    })


class ResearchRegressions(unittest.TestCase):
    def test_registration_requires_research_and_matching_liquidity_assumptions(self) -> None:
        spec = (FIXTURES.parents[1] / "specs" / "trend-v1.toml").read_text()
        _registered_settings(spec.encode())
        lines = [line for line in spec.splitlines() if not line.startswith("rival =")]
        with self.assertRaisesRegex(ValueError, "hypothesis, rival"):
            _registered_settings("\n".join(lines).encode())
        wrong_liquidity = spec.replace("liquidity_lookback_sessions = 20", "liquidity_lookback_sessions = 10")
        with self.assertRaisesRegex(ValueError, "20-session"):
            _registered_settings(wrong_liquidity.encode())

    def test_passive_sleeves_recover_exactly_when_prices_round_trip(self) -> None:
        data, schedule, settings, targets = hand_case()
        settings = replace(settings, starting_cash_usd=Decimal(100))
        up, recovered = date(2026, 12, 15), date(2026, 12, 16)
        bars = tuple(replace(bar, adjusted_close=Decimal(3 if bar.session == up else 2))
                     if bar.symbol == "SPY" else replace(bar, adjusted_close=Decimal(1)) for bar in data.bars)
        result = evaluate(replace(data, bars=bars), schedule, settings, fixture_targets=targets)
        for portfolio in (Portfolio.BUY_HOLD_SPY, Portfolio.BUY_HOLD_80_20):
            rows = {row.session: row for row in result.ledger if row.portfolio is portfolio}
            entry = rows[settings.first_fill_session]
            self.assertGreater(rows[up].wealth_after_fees_usd, entry.wealth_after_fees_usd)
            self.assertEqual(rows[recovered].wealth_after_fees_usd, entry.wealth_after_fees_usd)
            self.assertEqual(rows[settings.last_mark_session].wealth_after_fees_usd, entry.wealth_after_fees_usd)
            self.assertEqual(rows[settings.last_mark_session].gross_interval_return, 0)

    def test_signal_exact_tie_is_scale_invariant_and_ignores_future_rows(self) -> None:
        data, _, settings, _ = hand_case()
        first_signal, fill = date(2008, 1, 4), date(2008, 1, 7)
        calendar = xnys(date(2007, 1, 3), fill)
        schedule = weekly_schedule(calendar, first_signal, fill)
        days = [day.date() for day in calendar.sessions_in_range(date(2007, 1, 3), first_signal)][-200:]
        template = next(bar for bar in data.bars if bar.symbol == "SPY")
        settings = replace(settings, first_fill_session=fill, last_mark_session=fill)

        # An exact non-flat tie requires the final close to equal the inclusive 200-day mean.
        bars = tuple(replace(
            template, session=day, adjusted_close=Decimal(level),
            adjusted_source=replace(template.adjusted_source, row_number=index),
        ) for index, (day, level) in enumerate(zip(days, [1, 3] + [2] * 198, strict=True), 1))
        baseline, = trend_decisions(bars, schedule, settings)
        self.assertEqual(baseline.target_symbol, "BIL")
        self.assertEqual(baseline.trailing_mean, 2)
        self.assertEqual(len(baseline.signal_sources), 200)
        self.assertEqual(baseline.signal_sources[-1], bars[-1].adjusted_source)
        newer = replace(template, session=fill, adjusted_close=Decimal("99999.99"))
        self.assertEqual(trend_decisions(bars + (newer,), schedule, settings), (baseline,))
        scaled = tuple(replace(bar, adjusted_close=bar.adjusted_close * Decimal("1.019387755")) for bar in bars)
        decision, = trend_decisions(scaled, schedule, settings)
        self.assertEqual(decision.target_symbol, baseline.target_symbol)
        self.assertEqual(decision.signal_sources, baseline.signal_sources)

    def test_failed_publish_and_interrupted_attempt_remain_discoverable(self) -> None:
        with TemporaryDirectory() as directory:
            home = Path(directory) / "archive"
            with self.assertRaisesRegex(OSError, "injected publication failure"):
                with attempt(home, "fixture", DataKind.SYNTHETIC, Stage.EXPLORATORY) as (run, _):
                    failed_id = run.name
                    with patch("quantlab.records.os.rename", side_effect=OSError("injected publication failure")):
                        publish(run, {"report.md": b"invented"})
                    self.fail("The injected publication failure should propagate")
            self.assertFalse((run / "artifacts").exists())
            self.assertEqual(list(run.glob(".publish-*")), [])
            with self.assertRaises(KeyboardInterrupt):
                with attempt(home, "fixture", DataKind.SYNTHETIC, Stage.EXPLORATORY) as (run, _):
                    interrupted_id = run.name
                    self.assertEqual(list(list_runs(home))[-1]["status"], "running")
                    raise KeyboardInterrupt
            (run / ".lock").unlink()
            entries = list(list_runs(home))
            self.assertEqual([entry["run_id"] for entry in entries], [failed_id, interrupted_id])
            self.assertEqual([entry["status"] for entry in entries], ["failed", "interrupted"])
