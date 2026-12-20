import unittest
from decimal import Decimal as D

from quantlab.liquidity_quotes import HEADER, parse

QUOTE = "BIL,2024-07-03T17:00:00Z,99,101,,,,,"
BUY = "AGG,2024-07-03T16:59:00Z,99,101,2024-07-03T17:00:00Z,BUY,1,101,0.5"
SELL = "AGG,2024-07-05T13:30:00+00:00,199,201,2024-07-05T13:30:00Z,SELL,2,200.5,0"


def csv_bytes(*rows):
    return "\n".join((HEADER, *rows)).encode()


class QuotesTests(unittest.TestCase):
    def test_weighted_cost_and_even_median(self):
        result = parse(csv_bytes(QUOTE, BUY, SELL))
        self.assertEqual(result["BIL"], dict(quotes=1, fills=0, median_spread_bp="200", realized_bp=None))
        self.assertEqual(result["AGG"]["fills"], 2)
        self.assertEqual(D(result["AGG"]["realized_bp"]), 10)
        self.assertEqual(D(result["AGG"]["median_spread_bp"]), 150)
        self.assertEqual(D(parse(csv_bytes(SELL))["AGG"]["realized_bp"]), -25)

    def test_time_and_session(self):
        for stamp in ("2024-07-03T17:00:00.000001Z", "2024-07-04T15:00:00Z",
                      "2024-07-03T13:29:59Z", "2024-07-03T15:00:00", "2026-01-05T16:30:00Z"):
            with self.assertRaises(ValueError):
                parse(csv_bytes(QUOTE.replace("2024-07-03T17:00:00Z",stamp)))
        for fill in ("16:58:59", "17:00:01"):
            with self.assertRaises(ValueError):
                parse(csv_bytes(BUY.replace("17:00:00",fill)))
        with self.assertRaises(ValueError):
            parse(csv_bytes(BUY.replace("16:59:00","16:58:59")))

    def test_bad_rows_and_duplicates(self):
        for raw in (csv_bytes(), b"wrong", b"\xff", csv_bytes(QUOTE, QUOTE.replace("Z","+00:00")),
                    csv_bytes(BUY, BUY.replace("16:59:00","16:59:01")),
                    csv_bytes(QUOTE.replace("BIL","SPY")), csv_bytes(QUOTE.replace("99","102")),
                    csv_bytes(BUY.replace(",1,",",0,")), csv_bytes(BUY.replace("BUY","")),
                    csv_bytes(BUY.replace("0.5","NaN")), csv_bytes(BUY.replace("0.5","-1"))):
            with self.assertRaises(ValueError):
                parse(raw)
