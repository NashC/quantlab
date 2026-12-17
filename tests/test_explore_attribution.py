"""Hand-computed matched comparisons using private synthetic P17 fixtures."""

from copy import deepcopy
from decimal import Decimal as D, localcontext
import json
import unittest
from unittest.mock import patch

import test_explore as fixtures
from test_explore_variants import request
from quantlab import explore_variants as variants
from quantlab.codec import digest, json_bytes
from quantlab.explore_attribution import explain


class AttributionTests(unittest.TestCase):
    def compare(self, qqq, bil, fee="100"):
        fx = fixtures.ExplorationTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp(closes={"QQQ": qqq, "BIL": bil})
        settings = request() | dict(starting_cash_usd="10100", fee_bp=fee)
        settings["portfolio"]["weights"] = {"QQQ": "50", "BIL": "50"}
        self.root = fx.root / "p18"
        with patch.object(variants, "_provenance", return_value={}):
            return variants.run(self.root, settings, database=fx.database, quality=fx.quality)

    def test_distinct_troughs_recovery_open_and_excluding_peak_costs(self):
        report = self.compare([10, 8, 11], [10, 16, 8])
        with localcontext(prec=6):
            episodes = explain(report)
        self.assertEqual(episodes, json.loads(json.dumps(episodes)))
        self.assertEqual(episodes, explain(variants.reopen(self.root, variants.identifier(report))))
        b, p = episodes["benchmark"], episodes["portfolio"]
        self.assertEqual((b["peak"], b["trough"], b["recovery"], b["days_from_trough"]),
                         ("initial_cash", "2025-04-01", "2025-04-02", 1))
        # Benchmark falls to $8,000 while the mix rises to $12,000 less $40 in fees.
        self.assertEqual(D(b["difference"]["net_return"]) * 10100, 3960)
        self.assertEqual(D(b["difference"]["costs"]) * 10100, -40)
        self.assertEqual((p["peak"], p["trough"], p["recovery"], p["days_from_trough"]),
                         ("2025-04-01", "2025-04-02", None, 0))
        # Reset at the peak. Each sleeve starts at $5,980. QQQ gains 37.5%, BIL loses 50%.
        self.assertEqual(D(p["loss"]), D("0.0625"))
        self.assertEqual(D(p["portfolio"]["costs"]), 0)
        self.assertEqual(D(p["benchmark"]["net_return"]), D("0.375"))
        self.assertEqual(D(p["difference"]["net_return"]), D("-0.4375"))
        self.assertEqual(D(p["difference"]["sleeves"]["QQQ"]), D("-0.1875"))
        self.assertEqual(D(p["difference"]["sleeves"]["BIL"]), D("-0.25"))

    def test_entry_drift_and_two_leg_fees_inside_window(self):
        report = self.compare([10, 8, 6], [10, 11, 11])
        episode = explain(report)["portfolio"]
        self.assertEqual((episode["peak"], episode["trough"]), ("initial_cash", "2025-04-02"))
        # Entry costs $100. Marks of $4,000 and $5,500 reset to $4,742.50 each
        # after $15 in fees. The final QQQ decline loses another $1,185.625.
        for key, qqq, bil, fees, net in [
            ("portfolio", "-2185.625", "500", "-115", "-1800.625"),
            ("benchmark", "-4000", "0", "-100", "-4100"),
            ("difference", "1814.375", "500", "-15", "2299.375"),
        ]:
            row = episode[key]
            self.assertEqual(D(row["sleeves"]["QQQ"]) * 10100, D(qqq))
            self.assertEqual(D(row["sleeves"]["BIL"]) * 10100, D(bil))
            self.assertEqual(D(row["costs"]) * 10100, D(fees))
            self.assertEqual(D(row["net_return"]) * 10100, D(net))
            with localcontext(prec=90):
                self.assertEqual(sum(map(D, row["sleeves"].values())) + D(row["costs"]), D(row["net_return"]))

    def test_entry_only_and_no_drawdown(self):
        charged = explain(self.compare([10, 11, 12], [10, 11, 12]))
        self.assertEqual(charged["benchmark"], charged["portfolio"])
        p = charged["portfolio"]
        self.assertEqual((p["peak"], p["trough"], p["recovery"]), ("initial_cash", "2025-03-31", "2025-04-01"))
        self.assertEqual(D(p["portfolio"]["costs"]) * 10100, -100)
        self.assertEqual(D(p["difference"]["net_return"]), 0)
        flat = explain(self.compare([10, 10, 10], [10, 10, 10], fee="0"))
        self.assertEqual(flat, dict(benchmark=None, portfolio=None))

    def test_one_sided_drawdown_from_latest_equal_peak(self):
        episodes = explain(self.compare([10, 10, 8], [10, 10, 13], fee="0"))
        self.assertIsNone(episodes["portfolio"])
        b = episodes["benchmark"]
        self.assertEqual(b["peak"], "2025-04-01")
        self.assertEqual(D(b["difference"]["net_return"]), D("0.25"))

    def test_reject_unscored_unrelated_and_damaged_ledgers(self):
        report = self.compare([10, 8, 6], [10, 11, 11])
        for invalid in (dict(state="BLOCKED"), report["result"], report | dict(research_authorized=True)):
            with self.assertRaises(ValueError):
                explain(invalid)
        for kind in ("result", "ledger", "cash", "trade", "date", "summary"):
            damaged = deepcopy(report)
            result = damaged["result"]
            ledger, summary = result["ledgers"]["portfolio"], result["summary"]["portfolio"]
            if kind == "date":
                ledger[1]["date"] = ledger[0]["date"]
            elif kind == "summary":
                summary["drawdown"] = None
            elif kind == "trade":
                ledger[1]["sleeves"]["QQQ"]["trade_usd"] = "0"
            else:
                ledger[0]["cost_usd"] = "0"
            if kind != "ledger":
                summary["ledger_sha256"] = digest(json_bytes(ledger))
            if kind != "result":
                damaged["result_sha256"] = digest(json_bytes(result))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                explain(damaged)
