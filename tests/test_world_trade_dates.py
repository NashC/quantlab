import json
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import duckdb

from quantlab import world_database, world_trade_dates as trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.world_quality import rows


class TradingDatesTests(unittest.TestCase):
    def test_keeps_last_trading_day_and_excludes_later_bars(self):
        for rule in trade_dates.BATCH_RULES:
            with self.subTest(rule=rule.code):
                self.assertIsNone(trade_dates.classify(rule.last_trade, rule))
                self.assertEqual(trade_dates.classify(rule.last_trade + timedelta(days=1), rule), "after_last_trade")

    def test_only_verified_start_date_excludes_earlier_bars(self):
        for rule in trade_dates.BATCH_RULES:
            with self.subTest(rule=rule.code):
                if rule.first_trade is None:
                    self.assertIsNone(trade_dates.classify(rule.last_trade - timedelta(days=100), rule))
                else:
                    self.assertIsNone(trade_dates.classify(rule.first_trade, rule))
                    self.assertEqual(trade_dates.classify(rule.first_trade - timedelta(days=1), rule), "before_first_trade")

    def test_batch_only_proposes_reviewed_rows_at_a_matching_checkpoint(self):
        db = self.enterContext(duckdb.connect())
        world_database.initialize(db, trade_dates.VINTAGE)
        first, last = date(2026, 6, 2), date(2026, 6, 3)
        rules = tuple(trade_dates.TradingDates(code, code, None, start, last, ("https://example.com/dates",))
                      for code, start in (("DATED", first), ("ONE_BOUND", None), ("STALE", first), ("COLLISION", first)))
        for index, code in enumerate(("DATED", "ONE_BOUND", "STALE", "HINT", "COLLISION")):
            receipt = 1 + 3 * index
            db.execute("INSERT INTO listings VALUES (99,'US','delisted',?, ?,?,'NASDAQ','USD','ETF',NULL,true)",
                       [index, code, code])
            for offset, kind in enumerate(("eod", "div", "splits")):
                db.execute("""INSERT INTO receipts(id,job,kind,market,code,sha256,source_rows)
                              VALUES (?, ?,?,'US',?,?,?)""",
                           [receipt+offset, f"{kind} US {code}", kind, code, "a"*64, 4 if kind == "eod" else 0])
            for ordinal, volume in enumerate((0, 100, 100, 0)):
                session = date(2026, 6, 1) + timedelta(days=ordinal)
                db.execute("INSERT INTO prices VALUES (?,?,?,10,10,10,10,10,?)",
                           [receipt, ordinal, session, volume])
        db.execute("""INSERT INTO listings VALUES
                      (100,'US','active',0,'COLLISION','COLLISION','NASDAQ','USD','ETF',NULL,true)""")
        db.execute("UPDATE checkpoint SET responses=15, table_checks=?", [world_database.table_checks(db)])
        saved = db.execute("SELECT * FROM checkpoint").fetchone()
        quality = dict(projection_verified=True, checkpoint=dict(
            vintage=saved[0], schema=saved[1], screen_version=saved[2], responses=saved[3],
            source_sha256=saved[4], projection_key=world_database._projection_key(saved)))
        prices = rows(db, trade_dates.PRICE_ROWS, ["DATED"])
        one_bound_prices = rows(db, trade_dates.PRICE_ROWS, ["ONE_BOUND"])
        inputs = {"DATED": ("NASDAQ", digest(json_bytes(prices))),
                  "ONE_BOUND": ("NASDAQ", digest(json_bytes(one_bound_prices))),
                  "STALE": ("NASDAQ", "0"*64), "COLLISION": ("NASDAQ", "0"*64)}
        with patch.multiple(trade_dates, BATCH_RULES=rules, BATCH_INPUTS=inputs):
            report = trade_dates.batch_preview(db, quality)
            self.assertEqual(report, trade_dates.batch_preview(db, quality))
            with self.assertRaisesRegex(ValueError, "matching replay-verified"):
                stale = dict(quality, checkpoint=dict(quality["checkpoint"], projection_key="stale"))
                trade_dates.batch_preview(db, stale)
        proposal, one_bound = report["histories"]
        self.assertEqual(proposal["code"], "DATED")
        self.assertEqual(proposal["excluded_prices"], [
            dict(prices[0], reason="before_first_trade"), dict(prices[-1], reason="after_last_trade")])
        self.assertEqual(proposal["retained_rows"], 2)
        self.assertEqual(one_bound["excluded_prices"], [dict(one_bound_prices[-1], reason="after_last_trade")])
        self.assertEqual(report["skipped_rules"], [
            dict(code="COLLISION", reason="missing_or_changed_directory_identity"),
            dict(code="STALE", reason="reviewed_price_history_changed"),
        ])
        self.assertEqual([entry["code"] for entry in report["candidates"]], ["HINT", "ONE_BOUND", "STALE", "DATED"])
        self.assertEqual({c["code"]: (c["unresolved_leading_rows"], c["unresolved_trailing_rows"])
                          for c in report["candidates"]},
                         {"HINT": (1, 1), "ONE_BOUND": (1, 0), "STALE": (1, 1), "DATED": (0, 0)})
        self.assertEqual(report["counts"]["candidate_histories_with_unresolved_rows"], 3)
        self.assertEqual(rows(db, trade_dates.PRICE_ROWS, ["DATED"]), prices)

    def test_published_diff_distinguishes_changed_proposals_and_unresolved_receipts(self):
        def preview(identities, queue, skipped=()):
            prices = [dict(receipt=1, ordinal=ordinal, session=f"2026-06-{ordinal:02}",
                           reason=reason, volume="0") for ordinal, reason in identities]
            return dict(histories=[dict(market="US", code="ABC", excluded_prices=prices, evidence_sha256="hash")],
                        candidates=[dict(code=code, receipt=receipt, unresolved_leading_rows=leading,
                                         unresolved_trailing_rows=trailing) for code, receipt, leading, trailing in queue],
                        skipped_rules=[dict(code=code, reason="reviewed_price_history_changed") for code in skipped])

        before = preview([(1, "before_first_trade"), (2, "before_first_trade")],
                         [("ABC", 1, 1, 0), ("MORE", 2, 1, 2)])
        after = preview([(2, "after_last_trade"), (3, "after_last_trade")],
                        [("XYZ", 4, 1, 0), ("MORE", 2, 1, 0)], ["STALE"])
        diff = trade_dates.preview_changes(before, after)
        self.assertEqual([p["ordinal"] for p in diff["new_proposals"]], [3])
        self.assertEqual([p["ordinal"] for p in diff["removed_proposals"]], [1])
        self.assertEqual([p["after"]["ordinal"] for p in diff["revised_proposals"]], [2])
        revised, = diff["revised_proposals"]
        self.assertEqual(revised["before"]["expected_sha256"], revised["after"]["expected_sha256"])
        self.assertEqual(diff["newly_unresolved"], [dict(code="XYZ", receipt=4)])
        self.assertEqual(diff["revised_unresolved"],
                         [dict(code="MORE", receipt=2, before=dict(leading=1, trailing=2),
                               after=dict(leading=1, trailing=0))])
        self.assertEqual(diff["no_longer_unresolved"], [dict(code="ABC", receipt=1)])
        self.assertEqual(diff["newly_skipped_rules"], after["skipped_rules"])

    def test_amended_emfm_cutoff_preserves_trades_after_the_original_group_date(self):
        emfm, = (rule for rule in trade_dates.BATCH_RULES if rule.code == "EMFM")
        self.assertIsNone(trade_dates.classify(date(2024, 2, 20), emfm))
        self.assertIsNone(trade_dates.classify(date(2024, 5, 17), emfm))
        self.assertEqual(trade_dates.classify(date(2024, 5, 20), emfm), "after_last_trade")

    def test_reopened_snapshot_does_not_revise_an_unchanged_price_proposal(self):
        price = dict(receipt=1, ordinal=3, session=date(2024, 9, 27), close_price=Decimal("22.51"),
                     reason="after_last_trade")
        current = dict(histories=[dict(market="US", code="BNE", excluded_prices=[price], evidence_sha256="hash")],
                       candidates=[], skipped_rules=[])
        published = json.loads(json_bytes(current))
        self.assertFalse(any(trade_dates.preview_changes(published, current).values()))
