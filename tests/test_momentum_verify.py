import unittest
from decimal import Decimal as D
from unittest.mock import patch

from quantlab import momentum_cases, momentum_verify, strategy_walk
from test_strategy_walk import fixture


class MomentumVerificationTests(unittest.TestCase):
    def test_scientific_notation_from_source(self):
        rows = [dict(date="a", close="100000", total_index="1"),
                dict(date="b", close="100001", split="1", cash="0",
                     total_index="1.00001", total_return="1e-05")]
        momentum_verify._reconstruct(rows, ["a", "b"], "SPY")
        rows[1]["total_return"] = "2e-05"
        with self.assertRaises(ValueError):
            momentum_verify._reconstruct(rows, ["a", "b"], "SPY")

    def test_raw_signals_and_daily_accounting(self):
        panel = fixture(strategy_walk.sessions())
        panel["QQQ"] = panel.pop("SPY")
        targets, accounts = momentum_cases.evaluate(panel, "QQQ")

        def check():
            momentum_verify.verify(panel, "QQQ", targets, accounts)

        check()
        from quantlab import momentum_report
        summary = momentum_report.summarize("QQQ", accounts)
        momentum_verify.verify_summary("QQQ", accounts, summary)
        for field in ("mean_weight", "turnover", "cost_usd", "cagr", "max_drawdown", "ledger_sha256"):
            with self.subTest(field=field), patch.dict(summary["15"]["monthly"], {field: "999"}):
                with self.assertRaises(ValueError):
                    momentum_verify.verify_summary("QQQ", accounts, summary)
        for mapping, key, replacement in (
            (targets, "2017-01-03", D(0)),  # fill-day loss must not enter the signal
            (targets, "2017-02-01", D(".8")),  # flat trailing return
            (panel["QQQ"][80], "cash", "1"),
            (accounts["5"]["strategy"][10]["sleeves"]["QQQ"], "weight", "0"),
            (accounts["15"]["benchmark"][0], "fees_usd", "0"),
            (accounts["15"]["monthly"][0], "wealth_usd", "10000"),
            (accounts["5"], "monthly", accounts["5"]["benchmark"]),
        ):
            with self.subTest(key=key), patch.dict(mapping, {key: replacement}):
                with self.assertRaises(ValueError):
                    check()
