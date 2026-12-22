from unittest import TestCase

from quantlab import studio_international as pilot


class TorontoTests(TestCase):
    def setUp(self):
        self.days = pilot.sessions()
        self.history = dict(market="TO", code="XIU", listing=dict(
            venue="TO", currency="CAD", isin="CA46428D1087", asset_class="ETF", population="active"),
            prices=[dict(session=d,open_price="100",close_price="100",low="98",high="102",
                         adjusted_close="100",volume="1") for d in self.days],
            distributions=[],splits=[],screen_status="SCREENED",rejected_rows=[],
            source_findings=[],exclusions=[])

    def check(self):
        self.history["receipts"] = [dict(kind=k,source_rows=len(self.history[f]),intake_state="STORED")
                                    for k,f in (("eod","prices"),("div","distributions"),("splits","splits"))]
        return pilot.assess(self.history)

    def test_local_data_and_execution_gates(self):
        self.assertEqual(len(self.days),252)
        self.history["distributions"].append(dict(ex_date=self.days[1],currency="CAD",original_amount="1"))
        for r in self.history["prices"][1:]:
            r["close_price"]="99"
        result = self.check()
        self.assertEqual(result["local_checks"],"XTSE_SOURCE_CHECKS_PASSED")
        self.assertEqual(result["studio_qualification"],"BLOCKED")
        self.assertFalse(result["performance_enabled"])
        self.assertFalse(result["research_authorized"])
        self.assertTrue(result["usd_remaining"])
        self.history["prices"][12]["adjusted_close"]="90"
        self.assertEqual(self.check()["local_checks"],"BLOCKED")

    def test_bad_identity_session_and_event(self):
        self.history["listing"]["isin"]="OTHER"
        self.history["prices"][3]["session"]=self.days[2]
        self.history["distributions"].append(dict(ex_date=self.days[3],currency="USD",original_amount="2"))
        self.history["splits"].append(dict(ex_date=self.days[9]))
        result=self.check()
        self.assertEqual(result["local_checks"],"BLOCKED")
        self.assertEqual(result["duplicate_sessions"],[self.days[2]])
        self.assertEqual(result["missing_sessions"],[self.days[3]])
        self.assertNotIn("adjustment_check",result)
        self.assertGreaterEqual(len(result["blockers"]),5)

    def test_issuer_cash_is_independent_of_price_consistency(self):
        from decimal import Decimal
        cash = pilot.CASH.copy()
        for d,v in cash.items():
            self.history["distributions"].append(dict(ex_date=d,currency="CAD",original_amount=v))
        price=Decimal(100)
        for row in self.history["prices"]:
            price-=Decimal(cash.get(row["session"],"0"))
            row["close_price"]=str(price)
        self.assertEqual(self.check()["price_and_cash_checks"],"PASSED")
        self.assertTrue(self.check()["issuer_cash"]["verified"])
        self.history["distributions"][0]["original_amount"]="0.27499"
        self.assertEqual(self.check()["price_and_cash_checks"],"BLOCKED")
        self.assertFalse(self.check()["issuer_cash"]["verified"])

    def test_compounding_drift_fails(self):
        for i,r in enumerate(self.history["prices"]):
            r["adjusted_close"]=str(100+i/1000)
        result=self.check()
        self.assertEqual(result["local_checks"],"BLOCKED")
        self.assertLess(result["adjustment_check"]["maximum_daily_bp"]["backward"],1)
        self.assertGreater(result["adjustment_check"]["maximum_path_bp"]["backward"],1)
