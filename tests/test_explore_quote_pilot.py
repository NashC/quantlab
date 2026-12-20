from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest

from quantlab import explore_quote_pilot as pilot, pilot_requests, quote_coverage, quote_pilot_report
from quantlab.quote_plan_report import NAMES


def fixture():
    targets = [dict(symbol=s, session=day, close_utc=f"{day}T{hour}:00:00Z", orders=dict.fromkeys(NAMES,"-10"))
               for day,hour in (("2025-01-02",21),("2025-07-01",20))
               for s in sorted(quote_coverage.SYMBOLS)]
    source = dict(targets=targets, coverage=quote_coverage.evaluate(targets))
    policy = dict(queries=pilot_requests.build(targets), quote_plan_sha256="a"*64,
                  research_authorized=False, prospective_approved=False)
    return policy, source


def packet():
    return dict(result=pilot.compare(*fixture(), None), pages_sha256=None, research_authorized=False,
                plan_sha256="b"*64)


class PilotTests(unittest.TestCase):
    def test_unqueried_is_distinct_from_empty_and_invalid(self):
        self.assertIn("No requests sent", quote_pilot_report.render(packet()))
        policy, source = fixture()
        pages = {}
        for q in policy["queries"]:
            event = {"t":q["end"], "bp":99.98, "ap":100.02, "bs":10, "as":20, "c":["R"]}
            quotes = dict(BIL=[event], GLD=[dict(event, ap=99)])
            pages[q["asof"]] = [dict(request=q, response=dict(quotes=quotes, next_page_token=None))]
        result = pilot.compare(policy, source, json.dumps(pages).encode())
        self.assertEqual({o["state"] for o in result["observations"]}, {"MATCHED","CROSSED","MISSING"})
        for row in result["portfolios"].values():
            self.assertEqual((row["orders"],row["matched"],row["covered"],Decimal(row["half_spread_bp"])),
                             (54,2,"20",2))
        pages.pop("2025-01-02")
        with self.assertRaises(ValueError):
            pilot.compare(policy, source, json.dumps(pages).encode())

    def test_independent_checks_reject_incomplete_scope_and_false_matches(self):
        from quantlab import pilot_audit
        _, source = fixture()
        with self.assertRaisesRegex(ValueError, "Incomplete P45"):
            pilot_audit.calendar(source["targets"])
        data = packet()
        data["result"]["portfolios"]["agg"].update(matched=1, covered="10", half_spread_bp="1")
        with self.assertRaises(ValueError):
            quote_pilot_report.render(data)

    def test_weighted_fraction_audit(self):
        from quantlab import pilot_audit, pilot_exposure
        rows = [dict(symbol=s, session="2025-01-02", orders=dict.fromkeys(NAMES,v))
                for s,v in (("BIL","-300"), ("GLD","100"))]
        quotes = [dict(symbol=s, session="2025-01-02", state="MATCHED", bid=b, ask=a)
                  for s,b,a in (("BIL","99","101"), ("GLD","98","102"))]
        stats = pilot_exposure.evaluate(rows, dict.fromkeys(NAMES,dict(gross="400",tickets=2)), quotes)
        pilot_audit.verify(rows, quotes, stats)
        self.assertEqual(Decimal(stats["agg"]["half_spread_bp"]),125)
        stats["agg"]["half_spread_bp"] = "150"
        with self.assertRaisesRegex(ValueError, "half spread"):
            pilot_audit.verify(rows, quotes, stats)

    def test_dollar_shares_use_all_orders(self):
        p, source = fixture()
        source["targets"].append(dict(symbol="BIL",session="2014-01-02",close_utc="2014-01-02T21:00:00Z",
                                      orders=dict(agg="540")))
        source["coverage"] = quote_coverage.evaluate(source["targets"])
        row = pilot.compare(p, source, None)["portfolios"]["agg"]
        self.assertEqual((row["gross"],row["since_2016"],row["requested"],row["covered"]),
                         ("1080","540","540","0"))

    def test_denominator_and_duplicate_keys(self):
        p, source = fixture()
        with self.assertRaises(ValueError):
            pilot.compare(p, source, b'{"d":[],"d":[]}')
        source["coverage"]["agg"]["gross"] = "1"
        with self.assertRaises(ValueError):
            pilot.compare(p, source, None)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(quote_pilot_report.render(packet()))
