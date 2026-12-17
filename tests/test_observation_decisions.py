"""Synthetic P21 signals, receipt timing and persistent safety stops."""

from copy import deepcopy
from datetime import date
from decimal import Decimal as D
import unittest

from quantlab.explore import sessions_for
from quantlab.observation_decisions import decisions, schedule

END = "2025-06-30T22:00:00+00:00"


def fixture(rule="volatility"):
    start = date(2024, 10, 1) if rule == "volatility" else date(2023, 12, 29)
    days = sessions_for(start, date(2025, 6, 30))
    plan = dict(rule=rule, sessions=days, slots=schedule(rule, days))
    index = {day: [dict(date=day, received_utc=day + "T22:00:00+00:00",
                        SPY=dict(close="100", cash="0", split="1"),
                        BIL=dict(close="90", cash="0", split="1"))] for day in days}
    return plan, index


class ObservationDecisionTests(unittest.TestCase):
    def test_close_to_close_window_cutoff_and_simulated_target(self):
        # The split leaves wealth unchanged. A $5 payment on a $50 share
        # is a single 10% return, or 20% annualized sample volatility over 63 days.
        for rule, value, weight in (("momentum", ".1", ".8"), ("volatility", ".2", ".5")):
            with self.subTest(rule=rule):
                plan, index = fixture(rule)
                first = plan["slots"][0]
                self.assertEqual(first, dict(window_start=plan["sessions"][0], signal_date="2024-12-31",
                                             cutoff_utc="2025-01-02T13:00:00+00:00", fill_date="2025-01-02"))
                self.assertEqual(plan["slots"][3]["cutoff_utc"], "2025-04-01T12:00:00+00:00")
                index["2024-12-30"][0]["SPY"].update(close="50", split="2")
                index["2024-12-31"][0]["SPY"].update(close="50", cash="5")
                index["2024-12-31"][0]["received_utc"] = first["cutoff_utc"]
                self.assertEqual(decisions(plan, index, "2025-01-02T12:59:59+00:00"), [])
                before = deepcopy((plan, index))
                ticket, = decisions(plan, index, first["cutoff_utc"])
                self.assertEqual((plan, index), before)
                self.assertEqual(ticket["status"], "ORDER")
                self.assertAlmostEqual(D(ticket["statistic"]), D(value), delta=D("1e-45"))
                self.assertEqual(D(ticket["spy_weight"]), D(weight))
                self.assertRegex(ticket["evidence_sha256"], r"^[0-9a-f]{64}$")
                index["2025-01-02"][0]["SPY"]["close"] = "1"
                self.assertEqual(decisions(plan, index, END)[0], ticket)

    def test_late_observations_never_replace_misses_but_success_resets_count(self):
        plan, index = fixture("momentum")
        index["2024-12-31"][0]["received_utc"] = "2025-01-02T13:00:01+00:00"
        index["2025-02-28"][0]["received_utc"] = "2025-03-03T13:00:01+00:00"
        tickets = decisions(plan, index, END)
        self.assertEqual([t["status"] for t in tickets], ["MISSED", "ORDER", "MISSED", "ORDER", "ORDER", "ORDER"])
        self.assertEqual(tickets[0]["missing"], ["2024-12-31"])
        self.assertEqual(D(tickets[1]["spy_weight"]), 0)  # A valid flat signal goes entirely to BIL.
        del index["2024-12-31"]
        self.assertEqual(decisions(plan, index, END)[0], tickets[0])

    def test_two_misses_pause_even_when_old_gap_resolves(self):
        plan, index = fixture()
        old = plan["sessions"][0]
        self.assertLess(old, plan["slots"][1]["window_start"])
        index[old][0]["received_utc"] = "2025-02-03T13:00:01+00:00"
        tickets = decisions(plan, index, END)
        self.assertEqual([t["status"] for t in tickets], ["MISSED", "MISSED"] + ["PAUSED"] * 4)
        self.assertEqual(tickets[1]["missing"], [old])
        self.assertEqual(tickets[2]["missing"], [])
        self.assertIn("consecutive", tickets[2]["reason"])
        for ticket in tickets:
            self.assertIsNone(ticket["spy_weight"])
            self.assertIsNone(ticket["statistic"])

    def test_revision_pauses_at_first_visible_cutoff_without_rewriting_order(self):
        plan, index = fixture()
        original = decisions(plan, index, END)
        old = plan["sessions"][0]
        revision = deepcopy(index[old][0])
        revision["received_utc"] = plan["slots"][1]["cutoff_utc"]
        revision["BIL"]["cash"] = "1"
        index[old].append(revision)
        tickets = decisions(plan, index, END)
        self.assertEqual(tickets[0], original[0])
        self.assertNotEqual(tickets[1]["evidence_sha256"], original[1]["evidence_sha256"])
        self.assertEqual(tickets[1]["revisions"], [old])
        self.assertEqual([t["status"] for t in tickets[1:]], ["PAUSED"] * 5)

    def test_reject_calendar_drift_and_noncanonical_as_of(self):
        plan, index = fixture()
        for field in ("window_start", "signal_date", "fill_date", "cutoff_utc"):
            changed = deepcopy(plan)
            changed["slots"][1][field] = changed["slots"][0][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                decisions(changed, index, END)
        with self.assertRaises(ValueError):
            decisions(dict(plan, slots=plan["slots"][1:]), index, END)
        with self.assertRaises(ValueError):
            decisions(plan, index, "2025-01-02T08:00:00-05:00")
        plan["sessions"].pop(1)
        with self.assertRaises(ValueError):
            decisions(plan, index, END)
