"""Synthetic issuer inputs only."""

import json
import unittest
from decimal import localcontext

from quantlab.fund_flows import parse
from test_history_workbooks import sheet


def workbook(*rows, extra=False):
    fields = ["As Of", "NAV per Share", "Ex-Dividends", "Shares Outstanding"]
    optional = ["999"] if extra else []
    if extra:
        fields.append("Non-FV NAV")
    return (sheet("Holdings", [["01/05/2024"], ["iShares MSCI Emerging Markets ETF"]])
            + sheet("Historical", [fields] + [[day, nav, "0.2", shares] + optional
                                               for day, nav, shares in rows])).encode()


class FundFlowTests(unittest.TestCase):
    def test_net_issuance_at_current_nav_excludes_nav_moves_and_distributions(self):
        data = workbook(("Jan 05, 2024", "20.0025", "98"),
                        ("Jan 04, 2024", "22", "110"),
                        ("Jan 03, 2024", "21", "110"),
                        ("Jan 02, 2024", "20", "100"), extra=True)
        with localcontext() as ctx:
            ctx.prec = 2
            rows = parse("EEM", data)
        self.assertEqual(json.loads(json.dumps(rows)), rows)
        self.assertEqual([r["date"] for r in rows], [f"2024-01-0{n}" for n in range(2, 6)])
        self.assertEqual([r["net_flow_usd"] for r in rows], [None, "210", "0", "-240.0300"])
        self.assertEqual(rows[-1]["shares_outstanding"], 98)
        self.assertEqual(rows[-1]["nav_usd"], "20.0025")

    def test_missing_values_and_session_gaps_cannot_create_multiday_flows(self):
        for missing in [("--", "105"), ("21", "--")]:
            rows = parse("EEM", workbook(("Jan 02, 2024", "20", "100"),
                                         ("Jan 03, 2024", *missing),
                                         ("Jan 04, 2024", "21", "110"),
                                         ("Jan 08, 2024", "21", "105")))
            self.assertEqual([r["flow_status"] for r in rows],
                             ["first_session", "missing_input", "missing_previous", "session_gap"])
            self.assertTrue(all(r["net_flow_usd"] is None for r in rows))

    def test_non_session_is_retained_but_never_used_as_a_baseline(self):
        rows = parse("EEM", workbook(("Jan 12, 2024", "21", "100"),
                                     ("Jan 15, 2024", "20", "200"),
                                     ("Jan 16, 2024", "22", "103")))
        self.assertEqual(rows[1]["flow_status"], "non_session")
        self.assertIsNone(rows[1]["net_flow_usd"])
        self.assertEqual(rows[2]["net_flow_usd"], "66")

    def test_split_never_invents_a_creation_on_either_basis(self):
        for before in [("60", "100"), ("20", "300")]:
            rows = parse("EEM", workbook(("Jul 23, 2008", *before),
                                         ("Jul 24, 2008", "20", "300"),
                                         ("Jul 25, 2008", "21", "302")))
            self.assertEqual(rows[1]["flow_status"], "split_review")
            self.assertIsNone(rows[1]["net_flow_usd"])
            self.assertEqual(rows[2]["net_flow_usd"], "42")

    def test_large_jump_blocks_both_intervals_touching_suspect_observation(self):
        for jump in [("25", "100"), ("20", "80"), ("20", "60000"), ("10", "200")]:
            rows = parse("EEM", workbook(("Jan 02, 2024", "20", "100"),
                                         ("Jan 03, 2024", *jump),
                                         ("Jan 04, 2024", *jump)))
            self.assertEqual([r["flow_status"] for r in rows[1:]],
                             ["basis_review", "previous_basis_review"])
            self.assertTrue(all(r["net_flow_usd"] is None for r in rows))

    def test_malformed_or_wrong_sources_fail_closed(self):
        good = ("Jan 02, 2024", "12", "100")
        data = workbook(good)
        for ticker, invalid in [("IWM", data), ("ZZZ", data), ("EEM", workbook()),
                                ("EEM", workbook(good, good)), ("EEM", data.replace(b"Shares Outstanding", b"Units")),
                                ("EEM", workbook(("Jan 01, 2024", "10", "100")))]:
            with self.subTest(ticker=ticker), self.assertRaises(ValueError):
                parse(ticker, invalid)
        for nav, shares in [("NaN", "1"), ("0", "1"), ("-2", "2"), ("10", "1.5"), ("1", "0")]:
            with self.subTest(nav=nav, shares=shares), self.assertRaises(ValueError):
                parse("EEM", workbook((good[0], nav, shares)))
