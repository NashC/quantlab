import unittest

from quantlab.gold_event_batch import basis_check, cash_check, terms


class BatchEvidence(unittest.TestCase):
    def test_split_is_a_scenario_only(self):
        a=dict(kind="split",events=1,wrong_unit=False,ex_date="2015-01-02",amount=2,receipt=1)
        row=dict(action_count=1,action=a,prior=100,px=51,day=a["ex_date"],volume=1,recovered=False)
        result=basis_check(row)
        self.assertAlmostEqual(result["split_scenario"],.02)
        self.assertAlmostEqual(result["raw"],-.49)
        self.assertNotIn("split_scenario",basis_check(dict(row,action=None)))
        self.assertNotIn("split_scenario",basis_check(dict(row,recovered=True)))

    def test_cash_requires_matching_receipt(self):
        a=dict(kind="cash",events=1,wrong_unit=False,ex_date="2015-01-02",amount=1,receipt=1)
        ref=dict(receipt=1,px=99,prior_px=100,amount=1,day=a["ex_date"],vendor_return=0,ret=0)
        row=dict(id=1,code="A",action=a,reference=ref,prior=100,px=99,day=a["ex_date"],
                 volume=1,recovered=False,status=10)
        self.assertEqual(cash_check(row)["result"],"internal agreement")
        ref["receipt"]=2
        self.assertEqual(cash_check(row)["result"],"reference mismatch")

    def test_unsettled_and_conflicting_proceeds(self):
        row=dict(id=1,code="A",prior=99,previous="2015-01-02",day="2015-01-05")
        item=dict(code="A",panel_cik="42",cik="42",last_trade=row["previous"],prior_close="99",
                  cash="100",units="0",status="estimated",source="https://example.org",effective=row["day"])
        self.assertEqual(terms([item],row)["available_cash"],0)
        self.assertEqual(terms([item,dict(item,cash="101")],row)["result"],"conflicting terms")
        for update in (dict(successor="B"),dict(cik="43"),dict(effective="2015-01-06")):
            self.assertNotIn("gross_per_share",terms([dict(item,**update)],row))

    def test_contingent_right_and_malformed_terms(self):
        row=dict(id=61013,code="DOVA",prior=28.04,previous="2019-11-11",day="2019-11-12")
        r=dict(code="DOVA",panel_cik="1685071",cik="1685071",last_trade=row["previous"],
               prior_close="28.04",cash="27.5",units="0",status="estimated",
               source="https://example.org",effective=row["day"])
        result=terms([r],row)
        self.assertEqual(result["conditional_max"],"1.50")
        self.assertNotIn("gross_per_share",result)
        for update in (dict(effective="2019-11-11X"),dict(cash="malformed"),dict(cash="28")):
            self.assertNotIn("upfront",terms([dict(r,**update)],row))
