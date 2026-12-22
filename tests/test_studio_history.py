from unittest import TestCase
from unittest.mock import patch

from quantlab import explore_inputs, rotation_dates, rotation_rules, studio_history as history


class HistoryTests(TestCase):
    def setUp(self):
        self.spec = dict(schema=1, start_year=2012, end_year=2013, frequency="quarterly",
                         allocation="equal", lookback=63, fee_bp=5, equities=["AAA"],
                         equity_cap_pct=100, symbols=["AAA","BBB"], top_n=1)
        self.days = days = rotation_dates.sessions(dict(self.spec,start_year=2011))
        prices = [dict(session=d,open_price="100",close_price="100",adjusted_close="100",
                       high="100",low="100",volume="1") for d in days]
        self.histories = [dict(market="US",code=s,prices=prices.copy(),source_findings=[],
                               listing=dict(asset_class="ETF",currency="USD",venue="NASDAQ",isin=s),
                               rejected_rows=0,screen_status="SCREENED",exclusions=[],splits=[],
                               distributions=[],receipts=[dict(kind=k,source_rows=n,intake_state="STORED")
                               for k,n in (("eod",len(days)),("div",0),("splits",0))])
                          for s in ("AAA","BBB","BIL")]
        self.read = self.enterContext(patch.object(explore_inputs,"read_bundle",
            return_value=(dict(histories=self.histories,checkpoint={}),dict(bundle_sha256="a"*64))))

    def test_checks_each_start_once_without_scoring(self):
        reserve = self.histories[-1]
        reserve["exclusions"].append(dict(original=reserve["prices"].pop(0),reason="<unsafe>"))
        with patch.object(rotation_rules,"build") as score:
            report = history.analyze("pin",self.spec,"digest")
            score.assert_not_called()
        self.read.assert_called_once_with("pin","digest")
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["earliest"],2012)
        self.assertEqual([r["state"] for r in report["rows"]],["BLOCKED","READY","READY"])
        self.assertIn("BIL missing 1 warm-up",report["rows"][0]["blockers"][0])
        self.assertTrue(all(r["warmup"]>=253 for r in report["rows"]))
        self.assertIn("&lt;unsafe&gt;",history.render(report))

    def test_earlier_window_and_identity_collision(self):
        self.assertEqual(history.analyze("pin",self.spec)["earliest"],2011)
        self.histories[1]["listing"]["isin"]="AAA"
        self.assertIsNone(history.analyze("pin",self.spec)["earliest"])
        self.histories.append(self.histories[0])
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            history.analyze("pin",self.spec)
