from copy import deepcopy
from unittest import TestCase

import numpy as np

import test_explore as fixtures
from quantlab import archive_action_review as review
from quantlab import archive_qualification, explore_inputs


class ActionReviewTests(TestCase):
    def test_cash_gap_and_split_reconstruction(self):
        # First return is (98+5)/100-1. Then a two-for-one split is neutral.
        values = np.array([[.03],[0.]])
        backward, vendor = review.archive_sensitivity._paths(
            np.array([[100.],[98.],[49.]]),np.array([[95.],[98.],[98.]]),
            np.array([[0.],[5.],[0.]]),np.array([[1.],[1.],[2.]]),values)
        packet = dict(symbols=["AAA"],instruments=[
            dict(code="AAA", state="READY",reasons=[]),
            dict(code="BBB", state="BLOCKED",reasons=["unexplained adjusted return gap"]),
            dict(code="CCC", state="BLOCKED",reasons=["Invalid splits terms or units"])])
        result = review._review(packet, values, backward, vendor, 1, 1, {"AAA":set()})
        counts = result["summary"]
        self.assertEqual([counts[k] for k in ("distributions","splits","backward_only",
                         "contradictions","unresolved_actions","gap_over_1bp")],[1]*6)
        self.assertEqual(set(result["impact_bp"]),{"AAA"})
        self.assertAlmostEqual(result["impact_bp"]["AAA"],10000*((98/95)/1.03-1))
        # A per-day best fit cannot disguise mixed adjustment conventions.
        mixed = np.array([[backward[0,0]],[.03]])
        with self.assertRaisesRegex(ValueError,"Unexplained"):
            review._review(packet,np.full_like(mixed,.03),np.full_like(mixed,98/95-1),
                           mixed,2,0,{"AAA":set()})

    def test_blocked_only_has_no_modeled_impact(self):
        packet = dict(symbols=[], instruments=[
            dict(code="AAA", state="BLOCKED", reasons=["Incomplete div rows"]),
            dict(code="BBB", state="BLOCKED", reasons=["Missing listing ISIN"]),
            dict(code="CCC", state="BLOCKED", reasons=["Missing or inconsistent known split"])])
        returns = np.empty((2, 0))
        result = review._review(packet, returns, returns, returns, 0, 0, {})
        self.assertEqual(result["impact_bp"], {})
        self.assertEqual(set(result["findings"]), {"AAA", "CCC"})
        self.assertEqual(result["summary"]["contradictions"], 1)
        self.assertEqual(result["summary"]["unresolved_actions"], 1)
        self.assertEqual(result["summary"]["checked"], 0)

    def test_pin_and_projection_agree_and_reject_stale_inputs(self):
        fx = fixtures.ExplorationTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        days = ["2025-03-31","2025-04-01","2025-04-02"]
        db = dict(database=fx.database,quality=fx.quality)
        pin = dict(bundle=explore_inputs.pin(fx.database,fx.quality,fx.root/"pins",
                                             addresses=["US:BIL","US:QQQ","US:ZERO"]))
        for source in (db,pin):
            columns = {}
            report=archive_qualification.qualify(source,days,columns.__setitem__)
            packet=dict(days=days,symbols=list(columns),instruments=report["instruments"],
                        research_authorized=False,
                        source=dict(checkpoint=report["checkpoint"],pin=report.get("bundle_sha256")))
            values=np.zeros((2,3))
            before = deepcopy(packet)
            result=review.audit(source,days,packet,values)
            self.assertEqual(packet,before)
            self.assertEqual(result["summary"]["empty_dividends"],3)
            self.assertEqual(result["summary"]["empty_splits"],3)
            self.assertEqual(result["summary"]["both_fit"],3)
            self.assertEqual(result["impact_bp"],dict(BIL=0,QQQ=0,ZERO=0))
            for code in columns:
                self.assertEqual(len(result["findings"][code]),2)
            with self.assertRaisesRegex(ValueError,"Economic returns"):
                review.audit(source,days,packet,values+.01)
            with self.assertRaises(ValueError):
                review.audit(source,days,packet,values[:,1:])
            packet["source"]["checkpoint"]["responses"]+=1
            with self.assertRaisesRegex(ValueError,"Mismatched"):
                review.audit(source,days,packet,values)
