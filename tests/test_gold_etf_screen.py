from unittest import TestCase
from quantlab.gold_etf_events import inspect
from quantlab.gold_etf_screen import fingerprint


class EtfScreen(TestCase):
    def setUp(self):
        self.row=[23656,1015,66.94,66.13,31.0469,31.2249,14977778,10,
                  "cash",1.187,1,False,1,0,"2013-12-12"]

    def test_gain_matches_public_amount_but_is_not_authorized(self):
        x=inspect(self.row,"TNA","2013-12-12")
        self.assertEqual(x["check"],"Agrees at stated precision")
        self.assertFalse(x["authorized"])

    def test_hold_wrong_currency_duplicate_and_wrong_day(self):
        for index,value in ((11,True),(10,2),(14,"2013-12-11")):
            row=self.row.copy()
            row[index]=value
            with self.assertRaises(ValueError):
                inspect(row,"TNA","2013-12-12")

    def test_zero_volume_cannot_establish_a_trade(self):
        self.row[6]=0
        with self.assertRaises(ValueError):
            inspect(self.row,"TNA","2013-12-12")
        self.row[7:10]=[2,None,None]
        x=inspect(self.row,"TNA","2013-12-12")
        self.assertFalse(x["authorized"])
        self.assertEqual(x["reason"],"Zero volume")

    def test_release_binds_rankings_and_benchmark(self):
        d=dict(snapshot="a",quarters=[1],funds={"SPY":2})
        self.assertNotEqual(fingerprint(d),fingerprint(dict(d,quarters=[2])))
        self.assertNotEqual(fingerprint(d),fingerprint(dict(d,funds={"SPY":3})))
