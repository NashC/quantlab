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

    def test_missing_source_set_fails_closed(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quantlab.gold_event_review import verify_raw
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)/"breadth-v14"
            folder.mkdir()
            (folder/"actions.parquet").write_bytes(b"replacement")
            with self.assertRaises(ValueError):
                verify_raw(Path(tmp))

    def test_claim_requires_discovery_dates(self):
        day=date(2011,1,5)
        for asof in [None,date(2021,1,1),"2011-01-06"]:
            with self.assertRaises(ValueError):
                entitlement(Decimal(1),day,asof)
