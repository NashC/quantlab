from decimal import Decimal
import json
import unittest

from quantlab.pilot_selection import select

CLOSE = "2025-07-01T20:00:00Z"


def event(time, **fields):
    return {"t": "2025-07-01T" + time + "Z", "bp": 100, "ap": 101, "bs": 1, "as": 2,
            "c": ["R"], **fields}


class PilotSelectionTests(unittest.TestCase):
    def test_nanosecond_order_and_boundaries(self):
        last = json.loads(json.dumps(event("19:59:59.999999999")).replace('"bp": 100', '"bp": 100.00000000000001'),
                          parse_float=Decimal)
        first = event("19:59:59.999999998")
        self.assertEqual(select([last, first, event("20:00:00")], CLOSE),
                         dict(state="MATCHED", stamp=last["t"], bid="100.00000000000001", ask="101"))
        self.assertEqual(select([event("19:59:00")], CLOSE)["state"], "MATCHED")
        self.assertEqual(select([event("19:58:59.999999999"), event("20:00:00")], CLOSE)["state"],
                         "OUTSIDE_WINDOW")
        self.assertEqual(select([], CLOSE)["state"], "MISSING")

    def test_ambiguous_or_unknown_order(self):
        a, b = event("19:59:59.1"), event("19:59:59.100000000", bp=99)
        self.assertEqual(select([a, b], CLOSE)["state"], "AMBIGUOUS")
        self.assertEqual(select([a, b, event("19:59:59.100000001")], CLOSE)["state"], "MATCHED")
        for stamp in ("19:59:59.1234567890", "19:59:60", "19:59:58+01:00"):
            self.assertEqual(select([a, event(stamp)], CLOSE)["state"], "INVALID_TIMESTAMP")
        with self.assertRaises(ValueError):
            select([], "2025-07-01T20:00:00.0Z")

    def test_no_fallback_when_last_event_unusable(self):
        for reason, changes in (("CONDITION", dict(c=["R", "X"])), ("CONDITION", dict(c=None)),
                                ("INVALID_SIZE", {"as": 0}), ("INVALID_SIZE", dict(bs=1.2)),
                                ("INVALID_PRICE", dict(bp=False)), ("INVALID_PRICE", dict(ap=float("inf"))),
                                ("INVALID_PRICE", dict(bp=0)), ("CROSSED", dict(bp=102))):
            with self.subTest(reason=reason, changes=changes):
                self.assertEqual(select([event("19:59:01"), event("19:59:02", **changes)], CLOSE),
                                 dict(state=reason))
