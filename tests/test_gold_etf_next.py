from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from quantlab.gold_etf_next import pair


class NextQuoteTests(TestCase):
    def test_refuse_unpinned_source(self):
        with TemporaryDirectory() as root:
            (Path(root)/"CURE.csv").write_text("Date,Close,Volume")
            with self.assertRaises(ValueError):
                pair(Path(root),"CURE")

    @patch("quantlab.gold_etf_next.read_checked")
    def test_split_and_prior_session(self,read):
        read.return_value=("Date,Close,Volume\n2013-12-11,16.20000076,100\n"
                           "2013-12-12,15.59,100\n2020-04-01,1,100\n")
        self.assertEqual(list(map(str,pair(Path("."),"CURE"))),["64.80","62.36"])
        read.return_value=read.return_value.replace("12-11","12-10")
        with self.assertRaises(ValueError):
            pair(Path("."),"CURE")
