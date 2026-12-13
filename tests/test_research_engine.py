"""Hand-calculated cases for the reconstructed-index study engine."""

import unittest
from copy import deepcopy
from decimal import Decimal as D, ROUND_DOWN, localcontext

from quantlab.codec import digest, json_bytes
from quantlab.research_engine import simulate, validate_config, validate_rows


def _rows(last):
    dates = ["2025-12-31", "2026-01-02", "2026-01-05"]
    first, second = ("2", "2") if last == "20" else ("1", "3")
    return [dict(date=day, close=price, total_index=index, total_return=change,
                 cash="0" if i else None, split="1" if i else None, adjusted_close="999")
            for i, (day, price, index, change) in enumerate(zip(
                dates, ["10", str(D(first) * 10), last], ["1", first, second],
                [None, str(D(first) - 1), str(D(second) / D(first) - 1)], strict=True))]


def _config():
    return dict(
        schema=1, starting_cash_usd="101", fee_bp="60", slippage_bp="40", rolling_sessions=1,
        benchmark="base", portfolios={
            "mix": dict(weights={"SPY": "0.5", "BIL": "0.5"}, frequency="annual"),
            "base": dict(weights={"SPY": "0.5", "BIL": "0.5"}, frequency="buy_and_hold"),
            "equity": dict(weights={"SPY": "1"}, frequency="quarterly"),
        }, stress=[dict(name="year_end", start="2025-12-31", through="2026-01-02")],
    )


class ResearchEngineTests(unittest.TestCase):
    def setUp(self):
        self.panel = {"SPY": _rows("20"), "BIL": _rows("30")}
        self.config = _config()

    def test_entry_and_two_leg_costs_and_benchmark(self):
        result = simulate(self.panel, self.config)
        first, reset, final = result["ledgers"]["mix"]
        self.assertEqual(D(first["wealth_usd"]), 100)
        self.assertEqual(D(first["fees_usd"]), D(".6"))
        self.assertEqual(D(first["slippage_usd"]), D(".4"))
        self.assertEqual(reset["action"], "rebalance")
        self.assertEqual(D(reset["wealth_before_costs_usd"]), 150)
        self.assertEqual(D(reset["sleeves"]["SPY"]["trade_usd"]), D("-25.25"))
        self.assertEqual(D(reset["sleeves"]["BIL"]["trade_usd"]), D("24.75"))
        self.assertEqual(D(reset["cost_usd"]), D(".5"))
        self.assertEqual(D(final["wealth_usd"]), 299)
        self.assertEqual(final["action"], "hold")
        summary = result["summary"]["mix"]
        self.assertEqual(D(summary["fees_usd"]), D(".9"))
        self.assertEqual(D(summary["slippage_usd"]), D(".6"))
        self.assertEqual(D(result["summary"]["base"]["ending_wealth_usd"]), 250)
        self.assertEqual(D(result["summary"]["equity"]["ending_wealth_usd"]), 200)
        self.assertEqual(D(result["summary"]["base"]["annualized_tracking_error"]), 0)
        self.assertAlmostEqual(D(summary["excess_return"]), D(49) / 101)
        self.assertEqual(summary["rolling"]["wins"], 1)
        self.assertEqual(summary["rolling"]["losses"], 1)
        self.assertEqual(D(summary["stress"]["year_end"]["total_return"]), D(".495"))
        self.assertEqual(D(summary["stress"]["year_end"]["benchmark_return"]), D(".5"))
        self.assertEqual(summary["drawdown"]["peak"], "initial_cash")
        self.assertEqual(summary["drawdown"]["recovery"], "2026-01-02")
        self.assertEqual(summary["ledger_sha256"], digest(json_bytes(result["ledgers"]["mix"])))

    def test_reverse_split_and_distribution_once_and_censored_recovery(self):
        self.panel["SPY"][1].update(close="15", split="0.5", cash="1", total_index="0.8", total_return="-0.2")
        self.panel["SPY"][2].update(close="15", total_index="0.8", total_return="0")
        self.config.update(fee_bp="0", slippage_bp="0", rolling_sessions=3)
        result = simulate(self.panel, self.config)["summary"]["equity"]
        self.assertEqual(D(result["ending_wealth_usd"]), D("80.8"))
        self.assertEqual(D(result["max_drawdown"]), D(".2"))
        self.assertEqual(result["drawdown"]["peak"], "2025-12-31")
        self.assertEqual(result["drawdown"]["trough"], "2026-01-02")
        self.assertEqual(result["drawdown"]["days_from_trough"], 3)
        self.assertIsNone(result["drawdown"]["recovery"])
        self.assertIsNone(result["rolling"])
        self.assertAlmostEqual(D(result["annualized_volatility"]), D("5.04").sqrt())

    def test_determinism_and_no_invented_short_sample_statistics(self):
        panel = {s: rows[:2] for s, rows in self.panel.items()}
        original = simulate(panel, self.config)
        self.assertIsNone(original["summary"]["base"]["annualized_volatility"])
        with localcontext(prec=6, rounding=ROUND_DOWN):
            self.assertEqual(simulate(dict(reversed(panel.items())), self.config), original)

    def test_reject_bad_config(self):
        for fields in (dict(schema=True), dict(starting_cash_usd="0"), dict(fee_bp="9960"),
                       dict(fee_bp="NaN"), dict(slippage_bp="-1"), dict(slippage_bp=2),
                       dict(benchmark="missing"), dict(portfolios={}), dict(rolling_sessions=True),
                       dict(stress=[*self.config["stress"]] * 2), dict(junk="discard")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_config({**self.config, **fields}, self.panel)
        for spec in (dict(weights={"SPY": "1", "GLD": "0"}), dict(weights={"SPY": "0.9"}),
                     dict(weights={"SPY": "1.1", "BIL": "-0.1"}), dict(frequency="weekly"), dict(label="a")):
            config = deepcopy(self.config)
            config["portfolios"]["mix"].update(spec)
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                validate_config(config, self.panel)
        with self.assertRaises(ValueError):
            validate_config(self.config, ["SPY", "BIL", "QQQ"])
        self.config["stress"][0]["through"] = "2026-01-01"
        with self.assertRaises(ValueError):
            simulate(self.panel, self.config)

    def test_reject_bad_or_unreconciled_rows(self):
        for i, fields in ((0, {"cash": "0"}), (0, {"total_index": "2"}), (0, {"total_return": "0"}),
                          (1, {"total_return": None}), (1, {"total_index": "NaN"}), (1, {"close": "0"}),
                          (1, {"split": "0"}), (1, {"cash": "-1"}), (1, {"cash": "0.0001"}),
                          (1, {"date": "2026-01-01"}), (2, {"date": "2026-01-02"}),
                          (2, {"total_index": "2.01"}), (2, {"total_return": "0.1"})):
            rows = deepcopy(self.panel["SPY"])
            rows[i].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_rows(rows)
        with self.assertRaises(ValueError):
            validate_rows(self.panel["SPY"][::2])
        self.panel["SPY"].pop()
        with self.assertRaises(ValueError):
            simulate(self.panel, self.config)

    def test_independent_share_check_rejects_corrupted_accounting_output(self):
        from unittest.mock import patch
        from quantlab import research_engine
        original = research_engine._entry

        def changed(mark, fee, slippage):
            row = original(mark, fee, slippage)
            if row["date"] == "2026-01-02":
                row["sleeves"]["SPY"]["after_usd"] = "0"
            return row

        with patch.object(research_engine, "_entry", changed), self.assertRaisesRegex(ValueError, "reconciliation"):
            simulate(self.panel, self.config)
