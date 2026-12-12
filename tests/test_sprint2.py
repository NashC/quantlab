"""Independent boundary cases for the predeclared economic checks."""

import unittest
from datetime import date, datetime, UTC, timedelta
from decimal import Decimal as D, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Row

from quantlab import diagnostics as q, paper, vintages
from quantlab.contracts import Portfolio, Stage
from quantlab.release import opportunities
from quantlab.spec import load_evaluation_settings

TREND, SPY, MIX = Portfolio
ROOT = Path(__file__).resolve().parents[1]


class EconomicChecks(unittest.TestCase):
    def test_episodes_use_common_dates_first_trough_and_open_rebound(self):
        spy = list(map(D, [100, 100, 89, 92, 88, 88, 100, 89, 100, 90, 91]))
        events = q.episodes(list(range(len(spy))), {SPY: spy, TREND: [D(100)] * len(spy), MIX: spy})
        self.assertEqual([(e["peak"], e["trough"], e["recovery"]) for e in events],
                         [(1, 4, 6), (6, 7, 8), (8, 9, None)])
        self.assertEqual([e["relief"] for e in events], [D(".12"), D(".11"), D(".1")])
        self.assertEqual(events[-1]["open_rebound"][SPY], D(91) / 90 - 1)

    def test_timing_identity(self):
        bars = [Row(symbol=s, session=i, adjusted_close=D(x)) for i, price in enumerate([100, 125, 100])
                for s, x in [("BIL", 100), ("SPY", price)]]
        def rows(values):
            return [Row(session=i, spy_weight_for_interval=D(i == 1), wealth_before_fees_usd=D(x),
                        wealth_after_fees_usd=D(x)) for i, x in enumerate(values)]
        with localcontext(prec=50):
            a = q.attribution({TREND: rows([100, 125, 125]), SPY: rows([100, 125, 100])}, bars)
            self.assertEqual(a["less_equity"], 0)
            self.assertAlmostEqual(a["timing"], D("1.25").ln(), places=45)

    def test_threshold_order_and_missing_evidence(self):
        base = {SPY: dict(cost=D(".02"), relief=D(".06")), MIX: dict(cost=D(".01"), relief=D(".01"))}
        events = [dict(recovery=True, relief=1)] * 2
        variants = {k: dict(comparison=base) for k in ("180", "220", "fee", "delay")}
        def score(n=2, **kw):
            return q.verdict(base, events, n, variants, 1, [], **kw)[0]
        self.assertEqual(score(), "inconclusive")
        base[MIX]["relief"] = 0
        self.assertEqual(score(0), "archive")
        self.assertEqual(score(valid=False), "invalid")
        base[MIX].update(relief=D(".01"), cost=0)
        self.assertEqual(score(), "extend_paper")
        self.assertEqual(score(1), "inconclusive")
        variants["delay"]["warnings"] = ["Unresolved BIL leg"]
        self.assertEqual(score(), "inconclusive")
        variants["delay"]["warnings"] = []
        variants.pop("fee")
        self.assertEqual(score(), "inconclusive")
        base[SPY]["cost"] += D("1e-20")
        self.assertEqual(score(0), "archive")

    def test_paired_paths_and_single_entry(self):
        w = [D(100), D(99)] + [D(99)] * 10
        paired = q.uncertainty({p: w for p in Portfolio}, 12)
        for block in ("126", "252"):
            for p in (SPY, MIX):
                self.assertEqual(paired[block][p], {"relief": [0, 0], "cost": [0, 0]})

    def test_overlap_rebasing_and_tiny_signal_reversal(self):
        from quantlab.calendar import xnys
        a, b = date(2015, 1, 2), date(2015, 12, 31)
        days = [d.date() for d in xnys(a, b).sessions_in_range(a, b)]
        def make(scale, correction):
            return Row(manifest=Row(snapshot_sha256="abc"), bars=[
                Row(session=d, symbol=s, raw_open=1, raw_high=1, raw_low=1, raw_close=1,
                    raw_volume_shares=1, adjusted_source=None,
                    adjusted_close=D(scale) + (D(correction) if d == b and s == "SPY" else 0))
                for d in days for s in ("SPY", "BIL")
            ])
        settings = load_evaluation_settings(ROOT / "specs/trend-v1.toml", Stage.FROZEN_HISTORICAL)
        old = make(1, 0)
        self.assertIn(b, vintages.overlap(old, make(3, 0), settings)["checked_signals"])
        with self.assertRaisesRegex(ValueError, "eligible target"):
            vintages.overlap(old, make(3, "1e-20"), settings)
        with self.assertRaisesRegex(ValueError, "return revision"):
            vintages.overlap(old, make(3, "0.01"), settings)

    def test_late_exit_carries_actual_holding(self):
        settings = load_evaluation_settings(ROOT / "specs/trend-v1.toml", Stage.FROZEN_HISTORICAL)
        days = [date(2026, 12, 24), date(2026, 12, 28)]
        schedule = opportunities(datetime(2026, 12, 23, tzinfo=UTC))
        self.assertEqual((schedule[0]["signal"], schedule[0]["fill"]), tuple(days))
        state = paper.initial()
        state.update(holding="SPY", last=days[0], balances={p: [D(100), D(0)] for p in Portfolio})
        data = Row(bars=[Row(symbol=s, session=d, adjusted_close=D(x), raw_close=D(x),
                             raw_source=None, adjusted_source=None, close_utc=None,
                             first_seen_at_utc=datetime(2026, 12, 28, 23, tzinfo=UTC))
                         for d, price in zip(days, [100, 80]) for s, x in [("SPY", price), ("BIL", 100)]])
        stamp = "2026-12-29T00:00:00+00:00"
        request = dict(at=stamp, received=stamp, only=False, close=False)
        from quantlab.codec import json_bytes
        import json
        plan = json.loads(json_bytes(dict(schedule=schedule)))
        auth = dict(authorized=stamp, verdict="extend_paper")
        event = paper.advance(state, plan, auth, settings, request, data)
        self.assertEqual(event["missed"], [1])
        self.assertIsNone(event["commitment"])
        self.assertEqual(event["marks"][0]["gross_return"], D("-.2"))
        self.assertEqual(state["holding"], "SPY")
        self.assertEqual(state["balances"][TREND][0], 80)

    def test_dedup_and_tamper(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            original = vintages.store(home, {"a": b"same"})
            new = vintages.store(home, {"b": b"same", "c": b"corrected"})
            self.assertEqual(original["a"], new["b"])
            self.assertEqual(len(list((home / "objects").iterdir())), 2)
            (home / "objects" / original["a"]).write_bytes(b"altered")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                vintages.load(home, original)

    def test_two_missed_rehearsals_close_without_entry(self):
        import json
        from quantlab.codec import json_bytes
        start = datetime(2026, 12, 23, tzinfo=UTC)
        weeks = opportunities(start)
        plan = json.loads(json_bytes(dict(schedule=weeks)))
        state = paper.initial()
        auth = dict(authorized=start.isoformat(), verdict="inconclusive")
        after = (weeks[1]["cutoff"] + timedelta(seconds=1)).isoformat()
        request = dict(at=after, received=after, only=False, close=False)
        event = paper.advance(state, plan, auth, None, request, None)
        self.assertEqual(event["missed"], [1, 2])
        self.assertTrue(state["closed"])
        self.assertIsNone(event["commitment"])
        self.assertEqual(state["holding"], "cash")

    def test_competing_writers_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from quantlab.records import read_json, record
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "claim.json"
            def claim(i):
                try:
                    record(path, dict(winner=i))
                    return i
                except FileExistsError:
                    return None
            with ThreadPoolExecutor(max_workers=4) as workers:
                results = list(workers.map(claim, range(8)))
            self.assertEqual([x for x in results if x is not None], [read_json(path)["winner"]])

    def test_portfolio_recovery_uses_first_trough_and_latest_peak(self):
        days = ["initial_cash"] + [date(2026, 1, n) for n in range(1, 7)]
        path = list(map(D, [100, 101, 101, 80, 80, 97, 101]))
        detail = q.drawdown_detail(days, path)
        self.assertEqual((detail["peak"], detail["trough"], detail["recovery"]), (days[2], days[3], days[6]))
        self.assertEqual(detail["days_from_trough"], 3)
        open_loss = q.drawdown_detail(days[:-1], path[:-1])
        self.assertIsNone(open_loss["recovery"])
        self.assertEqual(open_loss["days_from_trough"], 2)
        self.assertIsNone(q.drawdown_detail(days, sorted(path)))
        self.assertEqual(q.points(D(".0232")), "+2.32 pp")

    def test_block_bootstrap_charges_entry_once(self):
        # Constant post-entry wealth yields a single known observation in every draw.
        paths = {p: [D(100)] + [D(98 if p == TREND else 99)] * 601 for p in Portfolio}
        for controls in q.uncertainty(paths, 731).values():
            for control in (SPY, MIX):
                for value in controls[control]["relief"]:
                    self.assertAlmostEqual(value, -.01)
                for value in controls[control]["cost"]:
                    self.assertAlmostEqual(value, .99 ** (365.25 / 731) - .98 ** (365.25 / 731))

    def test_late_publication_does_not_create_a_commitment(self):
        from quantlab.records import record
        from unittest.mock import patch
        cutoff = datetime(2026, 12, 27, 23, tzinfo=UTC)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "000001.json"
            with patch("quantlab.records.now", return_value=cutoff + timedelta(microseconds=1)):
                with self.assertRaisesRegex(ValueError, "Deadline passed"):
                    record(path, {"target": "SPY"}, deadline=cutoff)
            self.assertFalse(path.exists())

    def test_reconcile_prior_fill_despite_stale_weekend_and_block_premature_close(self):
        from quantlab.codec import json_bytes
        import json
        weeks = opportunities(datetime(2026, 12, 23, tzinfo=UTC))
        plan = json.loads(json_bytes(dict(schedule=weeks)))
        fill = weeks[0]["fill"]
        at = weeks[1]["opens"].isoformat()
        auth = dict(authorized=weeks[0]["opens"].isoformat(), verdict="extend_paper")
        state = paper.initial()
        state.update(next_week=2, pending=dict(target="SPY", fill=fill, run="first"))
        settings = load_evaluation_settings(ROOT / "specs/trend-v1.toml", Stage.FROZEN_HISTORICAL)
        prices = Row(bars=[Row(session=fill, symbol=s, adjusted_close=D(100), raw_close=D(100),
                               adjusted_source=None, raw_source=None, close_utc=None,
                               first_seen_at_utc=weeks[1]["opens"]) for s in ("SPY", "BIL")])
        request = dict(at=at, received=at, only=False, close=False)
        event = paper.advance(state, plan, auth, settings, request, prices)
        self.assertIsNone(event["commitment"])
        self.assertIn("Stale", event["deferred"])
        self.assertEqual(len(event["marks"]), 3)
        self.assertEqual(state["next_week"], 2)
        self.assertEqual(state["holding"], "SPY")
        late = (weeks[1]["cutoff"] + timedelta(hours=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "Missing marks"):
            paper.advance(state, plan, auth, settings, dict(request, at=late, only=True, close=True), prices)
