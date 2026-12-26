from unittest import TestCase

from quantlab.gold_mark_replay import qualify, account
from quantlab.gold_quarter_lab import BATCH, PARENT


class ScopedReplay(TestCase):
    def setUp(self):
        self.row = dict(code="ECYT", day="2014-05-02", key=62747, volume=100,
                        prior_day="2014-05-01", prior=17.38, close=6.62,
                        status=13, receipt=None, cash=0, adj0=17.38, adj=6.62,
                        gross=6.62/17.38-1)
        self.q = dict(days=["2014-05-01","2014-05-02","2014-05-05"],
                      tape={62747:[0,None,0]})
        self.data = dict(snapshot=PARENT, batch=BATCH, quarters=[self.q])

    def test_preserve_loss_and_leave_source_untouched(self):
        mark = qualify(self.data, self.row)
        self.assertAlmostEqual(mark["value"], 6.62/17.38-1)
        self.assertIsNone(self.q["tape"][62747][1])

    def test_deny_unverified_and_conflicting_cases(self):
        for change in (dict(code="NTRI",day="2017-05-04"),dict(volume=0),dict(key=1),
                       dict(receipt=[1,2]),dict(status=10),dict(prior_day="2014-04-30")):
            with self.assertRaises(ValueError):
                qualify(self.data,dict(self.row,**change))

    def test_cannot_replace_existing_or_final_price(self):
        self.q["tape"][62747][1] = 0
        with self.assertRaises(ValueError):
            qualify(self.data,self.row)
        self.q["tape"][62747][1] = None
        self.q["days"].pop()
        with self.assertRaises(ValueError):
            qualify(self.data,self.row)

    def test_no_second_fallback(self):
        mark = qualify(self.data,self.row)
        self.q["tape"][62747][-1] = None
        with self.assertRaises(ValueError):
            account([self.q],"unused",mark,62747)
