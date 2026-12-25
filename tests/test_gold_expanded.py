import unittest
from quantlab.gold_expanded import diagnostic
from quantlab.gold_issuer_discovery import Directory


class ExpandedTests(unittest.TestCase):
    def test_split_scope(self):
        r = dict(market="US",code="EWU",isin="US46435G3341",currency="USD",
                 ex_date="2010-06-23",status="amount review",archive_amount="0.251",
                 evidence_amounts="0.50111")
        self.assertEqual(diagnostic(r),"split + possible rounding")
        self.assertEqual(diagnostic(dict(r,isin="different")),"unresolved")
        self.assertEqual(diagnostic(dict(r,ex_date="2016-11-07")),"unresolved")
        self.assertEqual(diagnostic(dict(r,status="withdrawn")),"withdrawn")
        self.assertEqual(diagnostic(dict(r,evidence_amounts="0.50 | 0.51")),"ambiguous")

    def test_directory(self):
        p = Directory("US")
        p.feed('<a href="https://example.com/us/products/1/a">X</a>'
               '<a href="/us/products/1/a">Y</a><a href="/us/products/2/b">Y</a>'
               '<a href="/us/products/1/a?fake">Z</a>')
        self.assertEqual(set(p.links),{"Y"})
        self.assertEqual(len(p.links["Y"]),2)
