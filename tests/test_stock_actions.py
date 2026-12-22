from decimal import Decimal as D, localcontext
from unittest import TestCase

from quantlab.stock_actions import apply_actions


DAY = "2025-04-01"


def action(kind, sid="A", **terms):
    event = dict(session=DAY, known_on="2025-03-28", evidence="fixture-1", kind=kind, security_id=sid)
    if kind != "split":
        event["settlement"] = DAY
    return dict(event, **terms)


class StockActions(TestCase):
    def test_opening_basis_and_order_independence(self):
        opening = {"A": D("5.5")}
        events = [action("split", ratio=".25"), action("dividend", cash_per_share="1.25")]
        with localcontext() as context:
            context.prec = 2
            out = apply_actions(opening, D(3), events, DAY)
        self.assertEqual(out, apply_actions(opening, D(3), events[::-1], DAY))
        self.assertEqual(opening["A"], D("5.5"))
        self.assertEqual(out["positions"], {"A": D("1.375")})
        self.assertEqual(out["cash"], D("9.875"))
        self.assertEqual(out["ledger"][0]["cash_received"], D("6.875"))
        self.assertEqual(out["ledger"][1]["shares_issued"], D("1.375"))
        self.assertEqual(out["exited"], [])

    def test_acquisition_rolls_into_existing_holding_without_extra_dividend(self):
        events = [action("merger", cash_per_share="3.25", successor_id="B", ratio="0.5"),
                  action("dividend", "B", cash_per_share="1.5"),
                  action("merger", "C", cash_per_share=0, successor_id="B", ratio="1.5")]
        out = apply_actions({"A": D(4), "B": D(2), "C": D(1)}, D(10), events, DAY)
        self.assertEqual(out["positions"], {"B": D("5.5")})
        self.assertEqual(out["cash"], D(26))
        self.assertEqual(out["exited"], ["A", "C"])

    def test_explicit_termination(self):
        events = [action("bankruptcy", cash_per_share=0),
                  action("delisting", "B", cash_per_share="4.5"),
                  action("merger", "C", cash_per_share=2, successor_id=None, ratio=0),
                  action("delisting", "D", cash_per_share=1)]
        out = apply_actions({"A": D(10), "B": D(2), "C": D(3)}, D(1), events, DAY)
        self.assertEqual(out["positions"], {})
        self.assertEqual(out["cash"], D(16))
        self.assertEqual(out["exited"], list("ABCD"))
        self.assertEqual(len(out["ledger"]), 3)

    def test_missing_or_unavailable_evidence_never_implies_zero(self):
        valid = action("bankruptcy", cash_per_share=0)
        for event in [action("delisting"), action("bankruptcy"), action("split", ratio=0),
                      action("merger", cash_per_share=0, successor_id=None, ratio=0),
                      action("merger", cash_per_share=2, successor_id="B", ratio=0),
                      *(dict(valid, cash_per_share=v) for v in (None, "NaN", "Infinity", -1, False, 1.2)),
                      *(dict(valid, **{k:"2025-04-02"}) for k in ("known_on","session")),
                      dict(valid, settlement="2025-03-31"), dict(valid, evidence=" "), dict(valid, security_id=""), dict(valid, currency="CAD")]:
            with self.subTest(event=event), self.assertRaises(ValueError):
                apply_actions({"A": D(1)}, D(1), [event], DAY)

    def test_ambiguous_order_and_double_counting_blocked(self):
        merger = action("merger", cash_per_share=0, successor_id="B", ratio="0.5")
        dividend = action("dividend", cash_per_share=1)
        for actions in ([merger, merger], [dividend, dividend], [merger, action("split", ratio=2)],
                        [merger, action("delisting", "B", cash_per_share=5)],
                        [dict(merger, successor_id="A")]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                apply_actions({"A": D(1)}, D(1), actions, DAY)
