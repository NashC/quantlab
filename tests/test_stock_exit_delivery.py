from unittest import TestCase
from unittest.mock import patch

from quantlab import stock_exit_delivery as delivery


class DeliveryTests(TestCase):
    def test_issuer_activity_never_credits_a_portfolio(self):
        result = delivery.report("2025-12-31")
        self.assertEqual(result["summary"], dict(entitlements=12, listing_only=3,
                         unclassified_removals=35, issuer_confirmations=6, dated_issuances=2,
                         broker_settlements=0))
        self.assertEqual(len(result["rows"]), 15)
        self.assertEqual(len(result["unknown_removals"]), 35)
        self.assertFalse(result["eligible_for_backtest"])
        for row in result["rows"]:
            self.assertFalse(row["bookable"])
            self.assertIsNone(row["settlement"])
            self.assertIsNone(row["cash_credit_on"])
            self.assertIsNone(row["shares_delivered_on"])
            if row["listing_notice"]:
                self.assertIsNone(row["entitlement"])
                self.assertIsNone(row["aggregate_confirmation"])

    def test_exxon_issuance_only_after_independent_filing(self):
        early = delivery.report("2024-08-05", symbol="PXD")["rows"][0]
        self.assertEqual(early["entitlement"]["successor_units"], "2.3234")
        self.assertIsNone(early["aggregate_confirmation"])
        late = delivery.report("2024-08-06", symbol="PXD")["rows"][0]
        self.assertEqual(late["aggregate_confirmation"]["issuer_share_issuance_on"], "2024-05-03")
        self.assertEqual(late["aggregate_confirmation"]["reported_shares"], 545_000_000)
        self.assertIsNone(late["shares_delivered_on"])

    def test_after_hours_acceptance_and_exact_discover_share_bridge(self):
        early = delivery.report("2025-07-31", symbol="DFS")["rows"][0]
        self.assertIsNone(early["aggregate_confirmation"])
        audit = delivery.report("2025-08-01", symbol="DFS")["rows"][0]["aggregate_confirmation"]
        self.assertEqual(audit["available"], "2025-08-01")
        bridge = audit["share_bridge"]
        self.assertEqual(bridge["target_shares"] * 10192, 256_511_991 * 10000 + 80)
        self.assertEqual(bridge["gross_rounded"] - bridge["fractional_adjustment"], 256_497_213)
        self.assertEqual(bridge["net_reissued"], 256_497_213)
        self.assertIsNone(audit["issuer_share_issuance_on"])

    def test_changed_share_count_or_merger_cannot_inherit_confirmation(self):
        key = "DFS", "2025-05-18"
        original = delivery._DISCLOSURES[key]
        with patch.dict(delivery._DISCLOSURES, {key: original._replace(shares=256_497_212)}):
            with self.assertRaisesRegex(ValueError, "reconcile"):
                delivery.report("2025-08-01", symbol="DFS")
        with patch.dict(delivery._DISCLOSURES, {("DFS", "2025-05-17"): original}, clear=True):
            self.assertIsNone(delivery.report("2025-08-01", symbol="DFS")["rows"][0]
                              ["aggregate_confirmation"])

    def test_mixed_cash_and_stock_are_aggregate_only(self):
        early = delivery.report("2025-09-09", symbol="ANSS")["rows"][0]
        self.assertIsNone(early["aggregate_confirmation"])
        late = delivery.report("2025-09-10", symbol="ANSS")["rows"][0]
        audit = late["aggregate_confirmation"]
        self.assertEqual(audit["reported_cash_usd"], 17_613_185_000)
        self.assertEqual(audit["reported_shares"], 30_000_000)
        self.assertIsNone(audit["issuer_cash_payment_on"])
        self.assertEqual(late["entitlement"]["cash_usd"], "199.91")

    def test_cash_only_disclosure_cannot_establish_share_delivery(self):
        key = ("JNPR","2025-07-02")
        original=delivery._DISCLOSURES[key]
        for altered in (original._replace(issuance_on=key[1]), original._replace(cash_usd=-1)):
            with patch.dict(delivery._DISCLOSURES,{key:altered}), self.assertRaises(ValueError):
                delivery.report("2025-12-31",symbol="JNPR")

    def test_unknown_and_contingent_remain_visible(self):
        result = delivery.report("2023-06-20", symbol="DISH")
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["unknown_removals"][0]["symbol"], "DISH")
        row = delivery.report("2025-12-31", symbol="WBA")["rows"][0]
        self.assertIsNone(row["entitlement"]["contingent"]["realized_usd"])
        self.assertIsNone(row["aggregate_confirmation"])
