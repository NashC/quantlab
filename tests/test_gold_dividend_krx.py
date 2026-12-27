import json
import unittest

from quantlab.gold_dividend_paths import reason
from quantlab.gold_krx_batches import bundles,parse


class DividendKrxTests(unittest.TestCase):
    def test_cash(self):
        row=[1,"cash",1,False,101,100,90,99,90,100,-.09,False]
        self.assertEqual(reason(row),"matched")
        for i,x in [(0,2),(1,"split"),(3,True),(4,None),(8,89),(9,101),(10,-.1),(11,True)]:
            bad=row.copy()
            bad[i]=x
            self.assertNotEqual(reason(bad),"matched")

    def test_one_request_per_day(self):
        paths={1:frozenset("ab"),2:frozenset("ab"),3:frozenset("bc")}
        plan=list(bundles(paths))
        self.assertEqual(plan[0]["paths"],[1,2])
        self.assertEqual(plan[1]["dates"],["c"])
        self.assertEqual(plan[1]["cumulative_paths"],3)

    def test_quote_validation(self):
        row=dict(ISU_CD="012345",BAS_DD="20200618",TDD_OPNPRC="10",TDD_HGPRC="12",
                 TDD_LWPRC="9",TDD_CLSPRC="11",ACC_TRDVOL="100")
        def decode(*records):
            return parse(json.dumps({"OutBlock_1":records}),"2020-06-18")
        self.assertEqual(decode(row),{"012345":11})
        self.assertIsNone(decode(dict(row,ACC_TRDVOL="0"))["012345"])
        with self.assertRaises(ValueError):
            decode(row,row)
        with self.assertRaises(ValueError):
            decode(dict(row,BAS_DD="20200619"))
