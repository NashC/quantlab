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

    def test_cli_stock_scope_matches_studio_and_rejects_duplicates(self):
        import argparse
        parser=argparse.ArgumentParser()
        m.add_settings(parser)
        args=vars(parser.parse_args("--symbols UBER ABNB --top 1 --start 2024-01-02".split()))
        self.assertEqual(m.settings_for_panel(args)["scope"],
                         dict(symbols=["ABNB","UBER"],start="2024-01-02",end="2025-12-31"))
        for invalid in (dict(symbols=["ABNB","ABNB"]),dict(start="2024-01-01"),
                        dict(top=3),dict(interval=0),dict(end="2024-01-03")):
            with self.assertRaises(ValueError):
                m.settings_for_panel(args|invalid)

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

    def test_all_127_baskets_exclude_unselected_and_match_dates(self):
        from itertools import combinations
        days=self.data["days"]
        for n in range(1,8):
            for names in combinations(m.NAMES,n):
                scope=dict(symbols=list(names),start=days[2],end=days[10])
                result=m.compare(self.data,scope=scope,lookback=4,top=1,fee_bp=0)
                self.assertEqual(result["ranked"]["fills"][0]["target"],[names[0]])
                self.assertEqual(result["matched_equal"]["fills"][0]["target"],list(names))
                for name in ("ranked","matched_equal","matched_spy"):
                    self.assertEqual(result[name]["first_purchase_session"],days[7])
                    self.assertEqual(result[name]["last_session"],days[10])
                    self.assertEqual(len(result[name]["marks"]),5)
                    for mark in result[name]["marks"]:
                        self.assertLess(abs(mark-D(10000)),D("1e-60"))

    def test_custom_window_preserves_unpaid_claim_and_excludes_prior_rights(self):
        days=self.data["days"]
        event=dict(security_id="ABNB",known_on=days[0],evidence="fixture",kind="dividend",
                   cash_per_share="1",settlement=days[12])
        self.data["events"]=[dict(event,session=days[2]),dict(event,session=days[8])]
        self.data["prices"]["ABNB"]=[D(100-(i>=2)-(i>=8)) for i in range(len(days))]
        scope=dict(symbols=["ABNB"],start=days[2],end=days[9])
        r=m.compare(self.data,scope=scope,lookback=3,top=1,fee_bp=0)["ranked"]
        self.assertEqual(len(r["receivables"]),1)
        self.assertAlmostEqual(r["ending_nav"],D(10000))
        self.assertAlmostEqual(r["ending_cash"],D(980000)/99)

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
