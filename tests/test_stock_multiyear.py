from datetime import date
from decimal import Decimal as D
import unittest

from quantlab import stock_multiyear as m


class LongStudyTests(unittest.TestCase):
    def setUp(self):
        days=m.explore.sessions_for(date(2024,1,2),date(2024,2,1))
        self.data=dict(days=days,events=[])
        for name in ("prices","adjusted","dollars"):
            self.data[name]={s:[D(100)]*len(days) for s in m.CODES}

    def test_no_lookahead_and_matched_timing(self):
        data=self.data
        for field in ("prices","adjusted"):
            data[field]["UBER"][4:]=[D(200)]*(len(data["days"])-4)
        r=m.compare(data,lookback=3,top=1,interval=3,fee_bp=0)
        first=r["ranked"]["fills"][0]
        self.assertEqual(first["target"],["ABNB"])
        self.assertEqual(first["execution"],data["days"][4])
        self.assertEqual(r["ranked"]["fills"][1]["target"],["UBER"])
        self.assertEqual(r["ranked"]["net_return"],0)
        for key in ("matched_spy","matched_equal"):
            self.assertEqual(r[key]["fills"][0]["execution"],first["execution"])
            self.assertEqual(len(r[key]["marks"]),len(data["days"])-3)

    def test_split_and_receivable(self):
        data=self.data
        days=data["days"]
        event=dict(security_id="SPY",known_on=days[0],evidence="fixture")
        data["events"]=[dict(event,kind="split",session=days[2],ratio="2"),
                        dict(event,kind="dividend",session=days[3],cash_per_share="1",settlement="2024-03-01")]
        data["prices"]["SPY"]=[D(100),D(100),D(50)]+[D(49)]*(len(days)-3)
        r=m.compare(data,lookback=5,fee_bp=0)
        self.assertEqual(r["full_spy"]["ending_cash"],9800)
        self.assertEqual(r["full_spy"]["ending_nav"],10000)
        self.assertEqual(r["matched_spy"]["receivables"],[])
        data["events"].pop()
        with self.assertRaisesRegex(ValueError,"adjusted path"):
            m.compare(data,lookback=5)

    def test_no_qualifiers_stay_in_cash_and_gaps_stop(self):
        r=m.compare(self.data,lookback=5,minimum=101)
        self.assertEqual(r["ranked"]["ending_cash"],10000)
        self.data["dollars"]["UBER"].pop()
        with self.assertRaises(ValueError):
            m.compare(self.data,lookback=5,minimum=101)
