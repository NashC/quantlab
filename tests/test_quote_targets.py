from decimal import Decimal
import unittest

from quantlab import history_accounts, quote_targets


def ledger(symbol, trades):
    rows = []
    for day in history_accounts.sessions():
        trade = Decimal(trades.get(day, "0"))
        amount = str(abs(trade))
        position = dict(trade_usd=str(trade), marked_usd=amount if trade < 0 else "0",
                        after_usd=amount if trade >= 0 else "0")
        rows.append(dict(date=day, traded_usd=amount, sleeves={
            "BIL": dict(trade_usd="0", marked_usd="0", after_usd="0"), symbol: position,
        }))
    return rows


class QuoteTargetTests(unittest.TestCase):
    def test_shared_close_separate_orders_early_close_dst_and_floor(self):
        portfolios = {
            "second": ledger("QQQ", {"2011-11-25": "-20", "2025-12-31": "1E-30"}),
            "first": ledger("QQQ", {"2010-12-31": "30", "2011-11-25": "20", "2012-01-03": "9E-31"}),
            "other": ledger("GLD", {"2025-07-07": "10"}),
        }
        self.assertEqual(quote_targets.build(portfolios), [
            dict(symbol="GLD", session="2025-07-07", close_utc="2025-07-07T20:00:00Z",
                 orders={"other": "10"}),
            dict(symbol="QQQ", session="2011-11-25", close_utc="2011-11-25T18:00:00Z",
                 orders={"first": "20", "second": "-20"}),
            dict(symbol="QQQ", session="2025-12-31", close_utc="2025-12-31T21:00:00Z",
                 orders={"second": "1E-30"}),
        ])

    def test_reconcile_both_sides_and_reject_tampering_even_in_warmup(self):
        rows = ledger("GLD", {"2025-12-31": "10"})
        rows[-1]["sleeves"]["BIL"] = dict(trade_usd="-10", marked_usd="10", after_usd="0")
        rows[-1]["traded_usd"] = "20"
        result = quote_targets.build({"test": rows})
        self.assertEqual([(r["symbol"], r["orders"]["test"]) for r in result],
                         [("BIL", "-10"), ("GLD", "10")])
        for change in (dict(date=rows[1]["date"]), dict(traded_usd="1"), dict(sleeves={}),
                       dict(sleeves=dict(rows[0]["sleeves"], BIL=dict(rows[0]["sleeves"]["BIL"],
                                                                    after_usd="1")))):
            with self.assertRaises(ValueError):
                quote_targets.build({"test": [dict(rows[0], **change), *rows[1:]]})
        with self.assertRaises(ValueError):
            quote_targets.build({"test": rows[:-1]})
