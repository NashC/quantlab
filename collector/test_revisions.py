import json
import unittest
from decimal import Decimal, localcontext

import collect
from revisions import compare

DAYS = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
A, B, C, D, E = DAYS


def bars(days, prices):
    rows = [dict(date=d, open=10, high=12, low=8, close=11, volume=100, adjusted_close=p)
            for d, p in zip(days, prices, strict=True)]
    return collect.normalize(json.dumps(rows), "eod", days, days[-1])


class RevisionTests(unittest.TestCase):
    def test_baseline_and_standing_action_flags(self):
        for kind, data, review in [
            ("eod", bars(DAYS, [9] * 5), False),
            ("div", {A: Decimal("0.1")}, False), ("div", {}, False),
            ("splits", {}, False), ("splits", {B: Decimal(2)}, True),
        ]:
            with self.subTest(kind=kind, review=review):
                self.assertEqual(compare(kind, None, data, None, DAYS),
                                 dict(status="baseline", changes=[], overlap_sessions=0,
                                      review=review))
                report = compare(kind, data, data, DAYS, DAYS)
                self.assertIs(report["review"], review)
                self.assertEqual(report["changes"], [])

    def test_rolling_rebase_ignores_new_and_expired_bars(self):
        old = bars(DAYS[:-1], [5, 6, 7, 8])
        new = bars(DAYS[1:], [12, 14, 16, 90])
        report = compare("eod", old, new, DAYS[:-1], DAYS[1:])
        self.assertEqual(report, dict(status="compared", changes=[], overlap_sessions=3,
                                      review=False))

    def test_each_raw_field_including_first_shared_session(self):
        old = bars(DAYS, [10] * 5)
        new = dict(old, **{A: tuple(map(Decimal, (11, 13, 9, 12, 101, 10)))})
        report = compare("eod", old, new, DAYS, DAYS)
        self.assertTrue(report["review"])
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report["changes"], [
            dict(date=A, field=field, prior=prior, current=current)
            for field, prior, current in [("open", "10", "11"), ("high", "12", "13"),
                                          ("low", "8", "9"), ("close", "11", "12"),
                                          ("volume", "100", "101")]])

    def test_strict_return_threshold_before_rounding(self):
        days = [A, B]
        old = bars(days, [3, 4])
        for end in ["4.0003", "3.9997", "4.00029"]:
            report = compare("eod", old, bars(days, [3, end]), days, days)
            self.assertFalse(report["review"])
        for end in ["4.00030000000001", "3.99969999999999"]:
            new = bars(days, [3, end])
            report = compare("eod", old, new, days, days)
            self.assertTrue(report["review"])
            with localcontext() as ctx:
                ctx.prec = 4
                self.assertEqual(report, compare("eod", old, new, days, days))

    def test_mid_series_adjustment_shows_both_affected_returns(self):
        old = bars(DAYS, [10] * 5)
        new = bars(DAYS, [10, 10, 8, 10, 10])
        report = compare("eod", old, new, DAYS, DAYS)
        self.assertEqual(report["changes"], [
            dict(date=C, from_date=B, field="adjusted_return", prior="0", current="-0.2"),
            dict(date=D, from_date=C, field="adjusted_return", prior="0", current="0.25")])

    def test_sparse_actions_ignore_rolloff_and_new_session(self):
        for kind, field in [("div", "unadjustedValue"), ("splits", "split_ratio")]:
            old = {A: Decimal(1), B: Decimal(2), C: Decimal(3)}
            new = {D: Decimal(5), C: Decimal(4), E: Decimal(6)}
            report = compare(kind, old, new, DAYS[:-1], DAYS[1:])
            self.assertTrue(report["review"])
            self.assertEqual(report["changes"], [
                dict(date=B, field=field, prior="2", current=None),
                dict(date=C, field=field, prior="3", current="4"),
                dict(date=D, field=field, prior=None, current="5")] +
                ([dict(date=E, field=field, prior=None, current="6")] if kind=="splits" else []))
        fresh = compare("div", {A: Decimal(1)}, {E: Decimal(1)}, DAYS[:-1], DAYS[1:])
        self.assertFalse(fresh["review"])

    def test_optional_dates_allow_future_payment_and_reject_malformed_dates(self):
        first = dict(date=A, currency="USD", unadjustedValue=1, paymentDate="2027-01-04")
        raw = json.dumps([first])
        self.assertEqual(collect.normalize(raw, "div", DAYS, E), {A: Decimal(1)})
        daily = collect.normalize(raw, "div", DAYS, E, include_dates=True)
        self.assertEqual(daily[A]["paymentDate"], "2027-01-04")
        self.assertIsNone(daily[A]["recordDate"])
        for invalid in ("2026-02-30", "20270104", 20270104):
            raw = json.dumps([dict(first, paymentDate=invalid)])
            with self.assertRaisesRegex(collect.Reject, "dividend date"):
                collect.normalize(raw, "div", DAYS, E, include_dates=True)

    def test_empty_prior_action_set_is_not_a_baseline(self):
        report = compare("splits", {}, {D: Decimal("0.5")}, DAYS, DAYS)
        self.assertEqual(report["changes"],
                         [dict(date=D, field="split_ratio", prior=None, current="0.5")])

    def test_outage_without_overlap_requires_review_even_for_empty_actions(self):
        for kind in ("splits", "div", "eod"):
            old = bars([A], [10]) if kind == "eod" else {}
            new = bars([E], [10]) if kind == "eod" else {}
            self.assertEqual(compare(kind, old, new, [A], [E]),
                             dict(status="insufficient_overlap", overlap_sessions=0,
                                  changes=[], review=True))

    def test_one_shared_bar_still_preserves_volume_revision(self):
        old = bars([A, B], [10, 10])
        new = bars([B, C], [8, 9])
        new[B] = (*new[B][:4], Decimal(99), new[B][-1])
        report = compare("eod", old, new, [A, B], [B, C])
        self.assertEqual(report["status"], "insufficient_overlap")
        self.assertTrue(report["review"])
        self.assertEqual(report["changes"],
                         [dict(date=B, field="volume", prior="100", current="99")])

    def test_incomplete_prior_or_unrecognized_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            compare("eod", {}, {}, None, DAYS)
        with self.assertRaises(ValueError):
            compare("eod", None, {}, DAYS, DAYS)
        with self.assertRaises(ValueError):
            compare("bad", None, {}, None, DAYS)


if __name__ == "__main__":
    unittest.main()


class BasisTests(unittest.TestCase):
    def test_causal_split_rebase(self):
        old = bars(DAYS, [10]*5)
        new = {d: (*v[:4], Decimal(200 if d<C else 100), v[-1]) for d,v in old.items()}
        def review():
            return compare("eod",old,new,DAYS,DAYS,old_splits={},new_splits={C:Decimal(2)})
        self.assertFalse(review()["review"])
        new[A] = (*new[A][:4], Decimal(202),new[A][-1])
        self.assertEqual(review()["changes"],[dict(date=A,field="volume",prior="100",current="101")])

    def test_late_split_and_vanished_cash(self):
        report=compare("splits",{}, {E:Decimal(2)},DAYS[:-1],DAYS[:-1])
        self.assertEqual(report["changes"][0]["date"], E)
        self.assertTrue(compare("div",{A:Decimal(1)}, {},DAYS,DAYS)["review"])
        self.assertFalse(compare("div",{}, {},DAYS,DAYS)["review"])
