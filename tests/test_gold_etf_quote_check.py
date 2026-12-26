from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quantlab.gold_etf_quote_check import quote, read_checked


class QuoteChecks(unittest.TestCase):
    def test_split_basis_and_storage_noise(self):
        self.assertEqual(quote("33.064998626708984",2),Decimal("66.13"))
        self.assertEqual(quote("13.895000457763672",4),Decimal("55.58"))
        self.assertNotEqual(quote("13.895000457763672",4),Decimal("55.5808"))

    def test_off_tick_and_bad_quotes(self):
        for factor in (True,0,3,16):
            with self.assertRaises(ValueError):
                quote("2.50",factor)
        for value in ("0.000001","13.8952","-1","0","NaN","Infinity"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                quote(value,4)

    def test_wrong_release(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)/"TNA.csv"
            p.write_text("Date,Close")
            with self.assertRaisesRegex(ValueError,"Unexpected release"):
                read_checked(p,"0"*64)
