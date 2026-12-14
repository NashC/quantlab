import unittest
from copy import deepcopy
from decimal import Decimal, localcontext

from quantlab.world_screen import screen


FIRST = "2025-05-01"
NEXT = "2025-05-02"
LAST = "2025-05-03"


def bar(day, close=100, adjusted=None, volume=20):
    return dict(date=day, open=close, high=close, low=close, close=close,
                adjusted_close=close if adjusted is None else adjusted, volume=volume)


def cash(day=NEXT, amount=1, currency="USD"):
    return dict(date=day, unadjustedValue=amount, currency=currency)


class ScreenTests(unittest.TestCase):
    def setUp(self):
        self.listings = [dict(market="US", code="A&B", population="active", currency="USD", supported=0)]
        self.histories = dict(eod=[bar(FIRST), bar(NEXT)], div=[], splits=[])

    def check(self):
        rows = screen("US", "A&B", self.listings, self.histories)
        self.assertEqual(len(rows), len(set(r[:3] for r in rows)))
        return rows

    def reasons(self):
        return [r[2] for r in self.check()]

    def test_pending_empty_and_complete_are_distinct(self):
        self.assertEqual(self.check(), [])
        self.histories["eod"] = []
        self.assertEqual([r[:4] for r in self.check()], [("BLOCK", "eod", "empty", 1)])
        self.histories = {}
        self.assertEqual([r[:4] for r in self.check()],
                         [("BLOCK", k, "pending", 1) for k in ("div", "eod", "splits")])

    def test_exact_identity_including_market_and_reused_code(self):
        self.listings.append(dict(self.listings[0], population="delisted"))
        self.assertEqual(self.check()[0][:3], ("BLOCK", "address", "ambiguous_identity"))
        self.listings[0]["market"] = "LSE"
        self.assertEqual(self.reasons(), ["listing_mismatch"])
        self.listings = []
        self.assertEqual(self.reasons(), ["listing_mismatch"])

    def test_date_order_duplicate_dates_and_invalid_rows(self):
        self.histories["eod"] = [bar(NEXT), bar(FIRST), bar(NEXT), bar("20250503"), {}, [], None]
        self.histories["div"] = [cash(), cash()]
        self.assertEqual([r[:4] for r in self.check()], [
            ("BLOCK", "eod", "date_order", 1),
            ("BLOCK", "eod", "duplicate_date", 1),
            ("BLOCK", "eod", "invalid_date", 2),
            ("BLOCK", "eod", "invalid_row", 2),
            ("REVIEW", "div", "duplicate_date", 1)])

    def test_distribution_metadata_cannot_mask_cash_or_single_price(self):
        self.histories["eod"] = [bar(FIRST)]
        self.assertEqual(self.reasons(), ["single_price"])
        self.histories["eod"].append(bar(NEXT))
        self.histories["div"] = [dict(cash(amount=10), paymentDate=FIRST, recordDate="2025-02-30",
                                      declarationDate=None, value="0")]
        self.assertEqual(self.reasons(), ["action_adjustment_gap", "invalid_adjusted_cash",
                                          "invalid_record_date", "payment_before_ex_date"])
        self.histories["div"] = [cash(FIRST), cash(NEXT), cash(FIRST)]
        self.assertIn("date_order", self.reasons())

    def test_decimal_strings_cannot_change_meaning_during_parsing(self):
        for value in ("1_0", " 10 ", "１０", "1.2.3"):
            self.histories["eod"] = [bar(FIRST), bar(NEXT, close=value)]
            self.assertEqual(self.reasons(), ["invalid_fields"])

    def test_validation_blocks_bad_fields_but_retains_ohlc_and_volume_warnings(self):
        self.histories["eod"] = [dict(bar(FIRST), high=99), bar(NEXT, volume=-1), bar(LAST, 0)]
        self.assertEqual(self.check(), [
            ("BLOCK", "eod", "invalid_close_or_volume", 2, NEXT),
            ("REVIEW", "eod", "price_range", 1, FIRST)])
        for value in (Decimal("NaN"), float("inf"), "1e1000000", False, [], None):
            self.histories["eod"] = [dict(bar(FIRST), adjusted_close=value)]
            self.assertEqual(self.reasons(), ["invalid_fields"])
        self.histories["eod"] = [bar(FIRST, volume=0), bar(NEXT, volume=0)]
        self.assertEqual(self.check()[-1], ("INFO", "eod", "zero_volume", 2, FIRST))
        self.assertIn("all_zero_volume", self.reasons())
        self.histories["eod"].append(bar(LAST))
        self.assertEqual(self.reasons(), ["zero_volume"])

    def test_no_cross_currency_or_duplicate_arithmetic(self):
        self.listings[0]["currency"] = "GBp"
        self.histories["div"] = [cash(currency="GBP")]
        self.assertEqual(self.reasons(), ["currency_mismatch"])
        self.listings[0]["currency"] = "NA"
        self.assertEqual(self.reasons(), ["unknown_currency"])
        self.listings[0]["currency"] = "USD"
        self.histories["div"] = [cash(), cash()]
        self.assertEqual(self.reasons(), ["duplicate_date"])
        self.histories["div"] = [cash()]
        self.histories["splits"] = [dict(date=NEXT, split="2/1")]
        self.assertEqual(self.reasons(), ["simultaneous_actions"])

    def test_failed_action_rows_do_not_trigger_adjustment_formula(self):
        self.histories["eod"] = [bar(FIRST), bar(NEXT, adjusted=105)]
        for bad in (cash(amount=0), cash(amount="nan"), cash(currency=10), dict(date=NEXT)):
            self.histories["div"] = [bad]
            self.assertEqual(self.reasons(), ["invalid_cash"])
        self.histories["div"] = []
        for ratio in ("1/1", "-1/2", "3/0", "NaN/1", "1/2/3", False, None, "1e90000000/1"):
            self.histories["splits"] = [dict(date=NEXT, split=ratio)]
            self.assertEqual(self.reasons(), ["invalid_split"])

    def test_event_alignment_and_gaps_do_not_invent_missing_sessions(self):
        self.histories["eod"] = [bar(FIRST), bar(LAST, adjusted=110), bar("2025-05-18", adjusted=250)]
        self.histories["div"] = [cash(FIRST), cash(), cash("2025-05-19")]
        self.assertEqual(self.reasons(), ["missing_event_bar", "calendar_gap", "no_prior_bar",
                                         "outside_price_span"])
        self.histories["eod"] = [bar(FIRST), bar("2025-05-15")]
        self.histories["div"] = []
        self.assertEqual(self.reasons(), [])

    def test_both_dividend_conventions_and_omitted_distribution(self):
        self.histories["div"] = [cash(amount=10)]
        # Close moved 100 -> 89. Reinvestment grows by 99/100,
        # a backward adjustment by 89/90. Either can be consistent.
        for rows in ([bar(FIRST, 100, 90), bar(NEXT, 89)], [bar(FIRST), bar(NEXT, 89, 99)]):
            self.histories["eod"] = rows
            self.assertEqual(self.check(), [])
        self.histories["eod"] = [bar(FIRST), bar(NEXT, 89)]
        self.assertEqual(self.reasons(), ["action_adjustment_gap"])
        self.histories["div"] = [cash(amount=100)]
        self.assertEqual(self.reasons(), ["nonpositive_ex_basis"])

    def test_split_adjustment_and_missing_endpoints(self):
        self.histories["splits"] = [dict(date=NEXT, split="2.000000/1.000000")]
        self.histories["eod"] = [bar(FIRST, 100, 50), bar(NEXT, 50)]
        self.assertEqual(self.check(), [])
        self.histories["eod"][0]["adjusted_close"] = 100
        self.assertEqual(self.reasons(), ["large_adjusted_move", "action_adjustment_gap"])
        del self.histories["splits"]
        self.assertEqual(self.reasons(), ["pending", "large_adjusted_move"])

    def test_boundaries_repeatability_and_no_mutation(self):
        self.histories["eod"] = [bar(FIRST), bar(NEXT, adjusted=Decimal("100.1"))]
        self.assertEqual(self.check(), [])
        self.histories["eod"][1]["adjusted_close"] = Decimal("100.10001")
        self.histories["eod"].append(bar(LAST, 70, Decimal("70.070007")))
        original = deepcopy((self.histories, self.listings))
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(self.reasons(), ["large_adjusted_move", "unexplained_adjustment"])
            self.assertEqual(ctx.prec, 2)
        self.assertEqual((self.histories, self.listings), original)
        self.assertEqual(self.reasons(), ["large_adjusted_move", "unexplained_adjustment"])
