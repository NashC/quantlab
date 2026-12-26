import unittest

from quantlab.gold_event_readiness import compare_amount, match_cash, match_splits, match_exits


class EventReadiness(unittest.TestCase):
    def test_display_precision_never_upgrades_a_match(self):
        self.assertEqual(compare_amount(.28,"0.28"),"exact amount")
        self.assertEqual(compare_amount(.28001,"0.28"),"precision review")
        self.assertEqual(compare_amount(2.055,"2.06"),"precision review")
        self.assertEqual(compare_amount(2.07,"2.06"),"amount conflict")

    def test_ambiguous_or_reused_ticker(self):
        ref=[1,"ABC","2015-01-02","0.28","2015-02-01","https://www.slickcharts.com/symbol/ABC/dividend"]
        row=dict(id=2,code="ABC",day=ref[2],amount=.28,result="internal agreement")
        for records in [[ref],[ref,ref]]:
            with self.assertRaises(ValueError):
                match_cash([row],records)

    def test_neither_ratio_nor_terms_grant_authority(self):
        split=match_splits([dict(code="ABC",split_factor=2)],
                           [["ABC",2,1,"https://www.sec.gov/test"]])[0]
        self.assertEqual(split["check"],"ratio only")
        row=dict(code="ABC",result="cash terms candidate",settlement=None,
                 available_cash=0,gross_per_share="10.0")
        ref=[["ABC","10","https://example.org"]]
        self.assertEqual(match_exits([row],ref)[0]["available_cash"],0)
        with self.assertRaises(ValueError):
            match_exits([dict(row,available_cash=10)],ref)
