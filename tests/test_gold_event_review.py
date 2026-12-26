from datetime import date
from decimal import Decimal
import unittest

from quantlab.gold_event_review import classify, entitlement


class HistoricalEvents(unittest.TestCase):
    def test_receivable_is_not_buying_power(self):
        day=date(2011,1,5)
        paid=date(2011,1,12)
        shares=Decimal("2.5")
        self.assertEqual(entitlement(shares,day,day),(15,0))
        self.assertEqual(entitlement(shares,day,paid,paid),(0,15))
        for q,t in [(shares,paid),(Decimal("NaN"),None),(Decimal("-1"),None),
                    (shares,date(2010,12,31))]:
            with self.assertRaises(ValueError):
                entitlement(q,day,day,t)

    def test_no_fill_from_dividend(self):
        events={"dividends":[{"day":"2016-01-04","id":78209}]}
        self.assertEqual(classify(78209,"2016-01-04",False,events),"gross dividend scenario")
        self.assertEqual(classify(78209,"2016-01-04",True,events),"trade required")
        self.assertEqual(classify(78209,"2016-01-05",False,events),"strict gap")
