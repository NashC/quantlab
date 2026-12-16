"""Synthetic full-calendar checks for the independent P16 share account."""

from copy import deepcopy
from datetime import date
from decimal import Decimal as D, localcontext
import json
import unittest

from quantlab import explore, explore_audit, research_engine
from quantlab.codec import digest, json_bytes


def example():
    """A steady equity advance followed by a final open loss, with one cash day and one split."""
    days = explore.sessions_for(date(2015, 12, 31), date(2025, 12, 31))
    histories = []
    for symbol in ("BIL", "QQQ"):
        prices, distributions, splits = [], [], []
        for index, day in enumerate(days):
            if symbol == "BIL":
                if day == "2017-11-30":
                    splits.append(dict(ex_date=day, terms="1/2"))
                price, adjusted = 200 if splits else 100, 100
            else:
                if index == 1:
                    distributions.append(dict(ex_date=day, original_amount="1", currency="USD"))
                price = 100 + max(0, index - 1) if day != days[-1] else 50
                adjusted = D(price) * (D("1.01") if index else 1)
            prices.append(dict(session=day, open_price=str(price), high=str(price), low=str(price),
                               close_price=str(price), adjusted_close=str(adjusted), volume="10"))
        histories.append(dict(code=symbol, market="US", prices=prices, distributions=distributions, splits=splits,
                              listing=dict(venue="NASDAQ", currency="USD", isin=f"US{symbol}", asset_class="ETF"),
                              source_findings=[], screen_status="SCREENED", rejected_rows=[], exclusions=[],
                              receipts=[dict(kind=kind, source_rows=len(rows), intake_state="STORED")
                                        for kind, rows in (("eod", prices), ("div", distributions), ("splits", splits))]))
    data = dict(dataset_version=2, checkpoint={"responses": 6}, research_authorized=False,
                scope=["US:BIL", "US:QQQ"], histories=histories)
    receipt, panel = explore.inspect_panel(data, days)
    config = explore.example_config()
    result = research_engine.simulate(panel, config)
    receipt.update(state="EXPLORATORY", schema=1, config=config, result=result, result_sha256=digest(json_bytes(result)))
    return data, receipt


class IndependentAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset, cls.receipt = example()

    def test_full_window_and_open_drawdown(self):
        with localcontext(prec=6):
            proof = explore_audit.audit(self.dataset, self.receipt)
        self.assertEqual((proof["sessions"], proof["resets"]), (2515, 40))
        self.assertFalse(proof["research_authorized"])
        self.assertEqual(proof["state"], "verified")
        self.assertEqual(json.loads(json.dumps(proof))["result_sha256"], self.receipt["result_sha256"])
        for mode in ("hold", "reset"):
            self.assertEqual(proof["ledger_sha256"][mode], self.receipt["result"]["summary"][mode]["ledger_sha256"])
            drawdown = proof["portfolios"][mode]["drawdown"]
            self.assertIsNone(drawdown["recovery"])
            self.assertEqual(drawdown["trough"], "2025-12-31")

    def test_first_trough_latest_peak_and_censored_recovery(self):
        days = ["2025-03-27", "2025-03-28", "2025-03-31", "2025-04-01", "2025-04-02"]
        detail = explore_audit._drawdown(days, list(map(D, (11000, 11000, 9000, 9000, 11000))))
        self.assertEqual((detail["peak"], detail["trough"], detail["recovery"]), (days[1], days[2], days[4]))
        self.assertEqual(detail["days_from_trough"], 2)
        detail = explore_audit._drawdown(days, list(map(D, (9000, 8000, 8500, 8010, 9500))))
        self.assertEqual((detail["peak"], detail["recovery"], detail["days_from_trough"]), ("initial_cash", None, 5))

    def test_resealed_trades_and_wrong_reset_are_dated_failures(self):
        for mode, field, value in [("hold", "cost_usd", "0"), ("reset", "action", "hold"),
                                   ("reset", "trade_usd", "0"), ("hold", "net_return", "NaN")]:
            with self.subTest(mode=mode, field=field):
                receipt = deepcopy(self.receipt)
                result = receipt["result"]
                ledger = result["ledgers"][mode]
                row = ledger[0 if field == "cost_usd" else 1]
                target = row["sleeves"]["QQQ"] if field == "trade_usd" else row
                target[field] = value
                result["summary"][mode]["ledger_sha256"] = digest(json_bytes(ledger))
                receipt["result_sha256"] = digest(json_bytes(result))
                with self.assertRaisesRegex(ValueError, row["date"]):
                    explore_audit.audit(self.dataset, receipt)

    def test_summary_recovery_and_hash_checks(self):
        with self.assertRaisesRegex(ValueError, "Dataset checksum"):
            explore_audit.audit(self.dataset, dict(self.receipt, input_format="d5_handoff"))
        for field in ("cagr", "ledger_sha256", "drawdown", "result_sha256", "dataset_sha256"):
            with self.subTest(field=field):
                receipt = deepcopy(self.receipt)
                if field in ("result_sha256", "dataset_sha256"):
                    receipt[field] = "0" * 64
                else:
                    summary = receipt["result"]["summary"]["hold"]
                    if field == "drawdown":
                        summary[field]["recovery"] = "2026-01-05"
                    else:
                        summary[field] = "0"
                    receipt["result_sha256"] = digest(json_bytes(receipt["result"]))
                with self.assertRaises(ValueError):
                    explore_audit.audit(self.dataset, receipt)

    def test_rejects_changed_assumptions_and_source_actions(self):
        for field, value in [("start", "2016-01-04"), ("research_authorized", True), ("state", "BLOCKED"),
                             ("config", dict(self.receipt["config"], fee_bp="0"))]:
            with self.assertRaises(ValueError):
                explore_audit.audit(self.dataset, dict(self.receipt, **{field: value}))
        for fund, event, key, value in [(0, "splits", "terms", "2/1"), (1, "distributions", "original_amount", "2")]:
            data = deepcopy(self.dataset)
            row = data["histories"][fund][event][0]
            row[key] = value
            with self.assertRaisesRegex(ValueError, row["ex_date"]):
                explore_audit.audit(data, self.receipt)
