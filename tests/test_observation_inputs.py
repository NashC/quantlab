"""Synthetic paired deliveries for the offline paper rehearsal."""

from decimal import Decimal as D, ROUND_UP, localcontext
import unittest

from quantlab import research_engine
from quantlab.codec import digest, json_bytes
from quantlab.observation_inputs import panel, snapshot, validate

DAYS = ["2025-07-02", "2025-07-03", "2025-07-07"]


def delivery(day, when=None):
    return dict(date=day, received_utc=when or day + "T20:00:00+00:00",
                SPY=dict(close="100", cash="0", split="1"), BIL=dict(close="90", cash="0", split="1"))


class ObservationInputTests(unittest.TestCase):
    def test_regular_dst_and_short_session_boundaries(self):
        for day, hour in (("2025-03-07", 21), ("2025-03-10", 20), ("2025-07-03", 17), ("2025-11-28", 18)):
            with self.subTest(day=day):
                row = delivery(day, f"{day}T{hour}:00:00+00:00")
                self.assertEqual(validate([day], [row]), {day: [row]})
                with self.assertRaisesRegex(ValueError, "before"):
                    validate([day], [delivery(day, f"{day}T{hour-1}:59:59+00:00")])

    def test_reject_invalid_sessions_and_receipt_ties(self):
        for days in (None, [], [None], ["20250702"], ["2025-07-04"], ["2025-07-05"],
                     ["9999-12-31"], DAYS[::-1], DAYS * 2):
            with self.subTest(days=days), self.assertRaises(ValueError):
                validate(days, [])
        row = delivery(DAYS[0])
        for observations in (None, {}, [None], [delivery("2025-07-08")], [dict(row, date=[])],
                             [row, delivery(DAYS[0])], [row, dict(row, SPY=dict(row["SPY"], close="99"))]):
            with self.subTest(observations=observations), self.assertRaises(ValueError):
                validate(DAYS, observations)

    def test_canonical_receipts_and_cutoffs(self):
        for stamp in (None, 123, "2025-07-02T20:00:00", "2025-07-02T20:00:00Z", "2025-07-02T16:00:00-04:00",
                      "2025-07-02T20:00:00.000+00:00", "2025-07-02 20:00:00+00:00", "2025-07-02T20:00:00-00:00",
                      "2025-07-32T20:00:00+00:00"):
            with self.subTest(stamp=stamp):
                with self.assertRaises(ValueError):
                    validate(DAYS, [dict(delivery(DAYS[0]), received_utc=stamp)])
                with self.assertRaises(ValueError):
                    snapshot({}, DAYS, stamp)

    def test_atomic_pair_and_decimal_contract(self):
        row = delivery(DAYS[0])
        invalid = [dict(row, IEF={}), dict(row, BIL=None), dict(row, SPY=dict(row["SPY"], adjusted="1"))]
        for key in row:
            invalid.append({k: v for k, v in row.items() if k != key})
        for symbol in ("SPY", "BIL"):
            for key in row[symbol]:
                invalid.append({**row, symbol: {k: v for k, v in row[symbol].items() if k != key}})
                bad = [None, True, 1, 1.5, "", " 1", "-1", "NaN", "Infinity", "1e9", "1" * 41]
                if key != "cash":
                    bad.append("0.00")
                for value in bad:
                    invalid.append({**row, symbol: {**row[symbol], key: value}})
        for item in invalid:
            with self.subTest(item=item), self.assertRaises(ValueError):
                validate(DAYS, [item])

    def test_outage_late_batch_and_inclusive_cutoff(self):
        first = delivery(DAYS[0])
        cutoff = "2025-07-07T20:01:00+00:00"
        late, current = (delivery(day, cutoff) for day in DAYS[1:])
        index = validate(DAYS, [current, late, first])
        earlier = snapshot(index, DAYS, "2025-07-07T20:00:59+00:00")
        self.assertEqual(earlier, snapshot(validate(DAYS, [first]), DAYS, "2025-07-07T20:00:59+00:00"))
        self.assertEqual(earlier["missing"], DAYS[1:])
        self.assertEqual(earlier["rows"], {DAYS[0]: first})
        self.assertEqual(snapshot(index, DAYS, cutoff),
                         dict(rows=dict(zip(DAYS, [first, late, current])), missing=[], revisions=[],
                              evidence_sha256=digest(json_bytes([first, late, current]))))
        self.assertEqual(snapshot(validate(DAYS, []), DAYS, cutoff)["missing"], DAYS)

    def test_later_mutation_cannot_rewrite_validated_evidence(self):
        day = DAYS[0]
        original = delivery(day)
        index = validate([day], [original])
        original["SPY"]["close"] = "700"
        visible = snapshot(index, [day], original["received_utc"])
        self.assertEqual(visible["rows"][day], delivery(day))
        visible["rows"][day]["BIL"]["cash"] = "15"
        self.assertEqual(index[day], [delivery(day)])
        self.assertEqual(visible["evidence_sha256"], digest(json_bytes([delivery(day)])))

    def test_first_visible_economics_survive_revisions_and_reversion(self):
        day = DAYS[0]
        first = delivery(day)
        duplicate = delivery(day, day + "T20:01:00+00:00")
        duplicate["BIL"].update(close="90.00", cash=".0", split="1.000")
        reverted = delivery(day, day + "T20:03:00+00:00")
        for symbol in ("SPY", "BIL"):
            for field in ("close", "cash", "split"):
                with self.subTest(symbol=symbol, field=field):
                    changed = delivery(day, day + "T20:02:00+00:00")
                    changed[symbol][field] = "1.00000000000000000000000000000000000001"
                    deliveries = [first, duplicate, changed, reverted]
                    index = validate(DAYS, deliveries[::-1])
                    self.assertEqual(index[day], deliveries)
                    before = snapshot(index, [day], duplicate["received_utc"])
                    self.assertEqual(before["revisions"], [])
                    self.assertEqual(before["evidence_sha256"], digest(json_bytes(deliveries[:2])))
                    for end in (changed, reverted):
                        result = snapshot(index, [day], end["received_utc"])
                        self.assertEqual(result["revisions"], [day])
                        self.assertEqual(result["rows"][day], first)
                    self.assertEqual(result["evidence_sha256"], digest(json_bytes(deliveries)))

    def test_opening_anchor_and_reinvestment_under_hostile_context(self):
        rows = {day: delivery(day) for day in DAYS}
        rows[DAYS[0]]["SPY"].update(cash="12", split="3")
        rows[DAYS[1]]["SPY"].update(close="50", cash="5", split="2")
        rows[DAYS[2]]["SPY"].update(close="45")
        rows[DAYS[1]]["BIL"].update(close="91")
        anchor = panel(rows, DAYS[:1])
        self.assertEqual(anchor["SPY"], [dict(date=DAYS[0], close="100", cash=None, split=None,
                                              total_return=None, total_index="1")])
        actual = panel(rows, DAYS)
        with localcontext(prec=3, rounding=ROUND_UP):
            self.assertEqual(panel(rows, DAYS), actual)
        for series in actual.values():
            research_engine.validate_rows(series)
        self.assertEqual([D(r["total_return"]) for r in actual["SPY"][1:]], [D(".1"), D("-.1")])
        self.assertEqual(D(actual["SPY"][-1]["total_index"]), D(".99"))
        self.assertAlmostEqual(D(actual["BIL"][-1]["total_index"]), D(1), delta=D("1e-60"))

    def test_no_panel_across_an_outage_or_mislabeled_delivery(self):
        rows = {day: delivery(day) for day in DAYS}
        with self.assertRaises(ValueError):
            panel(rows, DAYS[::2])
        rows[DAYS[1]] = rows[DAYS[2]]
        with self.assertRaises(ValueError):
            panel(rows, DAYS)
        del rows[DAYS[1]]
        with self.assertRaises(ValueError):
            panel(rows, DAYS)
