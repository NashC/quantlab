"""Offline P21 reconciliation on short, invented SPY/BIL histories."""

from decimal import Decimal as D, localcontext
import json
import unittest

from quantlab.observation_account import reconcile
from quantlab.observation_inputs import validate


WARMUP, FIRST, SECOND, THIRD, FOURTH = DAYS = [
    "2024-11-27", "2024-11-29", "2024-12-02", "2024-12-03", "2024-12-04",
]
END = "2024-12-05T14:00:00+00:00"
RATE = D("0.0005")
ENTRY = D(10000) / (1 + RATE)


def delivery(day, price, *, split="1", cash="0", received=None):
    return dict(date=day, received_utc=received or day + "T21:15:00+00:00",
                SPY=dict(close=price, cash=cash, split=split), BIL=dict(close="100", cash="0", split="1"))


class ObservationAccountTests(unittest.TestCase):
    def setUp(self):
        self.slots = [dict(fill_date=day, cutoff_utc=day + "T13:00:00+00:00") for day in DAYS[1:]]
        self.plan = dict(sessions=DAYS, slots=self.slots, fee_bp="5", starting_cash_usd="10000", through=FOURTH)
        self.rows = [delivery(WARMUP, "83"), delivery(FIRST, "100", received=FIRST + "T18:01:00+00:00"),
                     delivery(SECOND, "50", split="2"), delivery(THIRD, "60", cash="5"), delivery(FOURTH, "30")]

    def account(self, *tickets, as_of=END):
        decisions = [dict(slot, status="ORDER" if value not in ("MISSED", "PAUSED") else value,
                          spy_weight=None if value in ("MISSED", "PAUSED") else value)
                     for slot, value in zip(self.slots, tickets)]
        return reconcile(self.plan, validate(DAYS, self.rows), decisions, as_of)

    def test_short_session_pending_then_received_at_first_available_instant(self):
        before = self.account("0.4", as_of=FIRST + "T17:59:59+00:00")
        self.assertEqual(before["missing"], [])
        self.assertEqual(before["marks"], [])
        self.assertEqual(before["fills"][0]["status"], "PENDING")
        self.assertIsNone(before["fills"][0]["received_utc"])
        at_close = self.account("0.4", as_of=FIRST + "T18:00:00+00:00")
        self.assertEqual(at_close["missing"], [FIRST])
        self.assertEqual(at_close["marks"], [])
        self.assertEqual(at_close["fills"][0]["blocked_by"], FIRST)
        receipt = self.rows[1]["received_utc"]
        after = self.account("0.4", as_of=receipt)
        self.assertEqual(after["fills"][0]["status"], "FILLED")
        self.assertEqual(after["fills"][0]["received_utc"], receipt)
        self.assertEqual(after["marks"], self.account("0.4", "MISSED", "MISSED", "PAUSED")["marks"][:1])
        # The passive account can also enter with no usable warm-up.
        self.rows.pop(0)
        self.assertEqual(self.account("0.4", as_of=receipt), after)
        self.assertEqual(self.account("MISSED", as_of=receipt)["marks"][0]["benchmark_usd"],
                         after["marks"][0]["benchmark_usd"])

    def test_reject_future_and_omitted_decisions(self):
        with self.assertRaises(ValueError):
            self.account("0.4", "0.3", as_of=self.rows[1]["received_utc"])
        with self.assertRaises(ValueError):
            self.account("0.4")

    def test_single_close_fallback_rejects_invalid_or_duplicate_orders(self):
        self.rows.pop(0)
        at = self.rows[0]["received_utc"]
        for weight in ("NaN", "-1", "1.02", "0.81", "bad"):
            with self.subTest(weight=weight), self.assertRaises(ValueError):
                self.account(weight, as_of=at)
        self.slots[1] = self.slots[0]
        with self.assertRaises(ValueError):
            self.account("0.5", "0", as_of=at)

    def test_miss_carries_cash_then_positions_drift_and_pause_does_not_rebalance(self):
        report = self.account("MISSED", "0.5", "MISSED", "PAUSED")
        cash, entry, hold, pause = report["marks"]
        self.assertEqual([m["action"] for m in report["marks"]], ["cash", "entry", "hold", "hold"])
        self.assertEqual([f["fill_date"] for f in report["fills"]], [SECOND])
        self.assertEqual(cash["wealth_usd"], cash["cash_usd"])
        self.assertEqual(cash["cash_usd"], "10000")
        self.assertAlmostEqual(D(cash["benchmark_usd"]), ENTRY)
        self.assertAlmostEqual(D(cash["benchmark_cost_usd"]), ENTRY * RATE)
        self.assertAlmostEqual(D(entry["cost_usd"]), ENTRY * RATE)
        self.assertEqual(entry["cash_usd"], "0")
        self.assertAlmostEqual(D(hold["spy_usd"]), ENTRY * D("0.65"))
        self.assertAlmostEqual(D(hold["bil_usd"]), ENTRY * D("0.5"))
        self.assertAlmostEqual(D(hold["drift"]), D(65) / 115 - D("0.5"))
        self.assertLess(D(pause["drift"]), 0)
        self.assertAlmostEqual(D(pause["benchmark_usd"]), ENTRY * D("0.72"))
        for mark in (cash, hold, pause):
            self.assertEqual(D(mark["cost_usd"]), 0)
            self.assertEqual(D(mark["traded_usd"]), 0)

    def test_split_and_cash_before_two_leg_switch_and_no_terminal_sale(self):
        report = self.account("0.8", "MISSED", "0", "MISSED")
        self.assertEqual(json.loads(json.dumps(report)), report)
        entry, split, switch, end = report["marks"]
        self.assertEqual(entry["wealth_usd"], split["wealth_usd"])
        self.assertEqual(split["wealth_usd"], split["benchmark_usd"])
        sale = ENTRY * D("0.8") * D("1.3")
        purchase = sale * (1 - RATE) / (1 + RATE)
        self.assertAlmostEqual(D(switch["traded_usd"]), sale + purchase)
        self.assertAlmostEqual(D(switch["cost_usd"]), RATE * (sale + purchase))
        self.assertAlmostEqual(D(end["wealth_usd"]), ENTRY * D("0.2") + purchase)
        self.assertEqual(D(end["cost_usd"]), 0)
        self.assertEqual(D(end["cash_usd"]), 0)
        self.assertEqual(D(end["drift"]), 0)
        with localcontext(prec=7):
            self.assertEqual(self.account("0.8", "MISSED", "0", "MISSED"), report)

    def test_gap_blocks_later_orders_until_receipt_and_revision_never_rewrites_fills(self):
        late = "2024-12-05T12:00:00+00:00"
        self.rows[2]["received_utc"] = late
        self.rows.append(delivery(THIRD, "82", received=END))
        tickets = ("0.8", "MISSED", "0.5", "MISSED")
        waiting = self.account(*tickets, as_of=FOURTH + "T22:00:00+00:00")
        self.assertEqual(waiting["missing"], [SECOND])
        self.assertEqual([m["date"] for m in waiting["marks"]], [FIRST])
        self.assertEqual(waiting["fills"][1]["status"], "PENDING")
        self.assertEqual(waiting["fills"][1]["blocked_by"], SECOND)
        self.assertIsNone(waiting["fills"][1]["spy_close"])
        resolved = self.account(*tickets, as_of=late)
        self.assertEqual(resolved["missing"], [])
        self.assertEqual(resolved["revisions"], [])
        fill = resolved["fills"][1]
        self.assertEqual(fill["status"], "FILLED")
        self.assertEqual(fill["fill_date"], THIRD)
        self.assertEqual(fill["received_utc"], self.rows[3]["received_utc"])
        self.assertEqual(fill["reconciled_utc"], late)
        self.assertEqual(fill["spy_close"], "60")
        self.assertEqual(self.account(*tickets), dict(resolved, revisions=[THIRD]))
