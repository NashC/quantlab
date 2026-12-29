"""Offline end-to-end tests with a disposable Pi archive and fake provider."""
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

import warehouse as w
import health
import investigate
import discrepancies
import verify_delivery
import test_daily_backup as fixture

b, c = w.b, w.c


class FollowTests(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-10"
        self.bars = {d: (D(10),) * 4 + (D("10000"), D(10)) for d in ("2026-12-09", self.day)}
        self.ref = dict(bars={"SPY": self.bars}, cash={"SPY": {self.day: D("1.903516")}})

    def capture(self, name, volume=10000, amount="1.90352", split=False, expired=False):
        bars = self.bars.copy()
        bars[self.day] = (D(10),) * 4 + (D(volume), D(10))
        if expired:
            bars = {}
        return name, {"SPY": (bars, {self.day: D(amount)} if amount else {}, split)}

    def test_thresholds_and_precision_do_not_clear_flags(self):
        report = investigate.follow([self.capture("first", 9900)], self.ref, set())
        event, = report["events"]
        self.assertTrue(event["rounding"] and event["flag"])
        self.assertEqual(event["cash_gap_bp"], D(".004"))
        self.assertEqual(event["gap"], D(".000004"))
        self.assertEqual(investigate.follow([self.capture("b", 10100, "1.903517")],
                                            self.ref, set())["events"], [])
        cash, vol = investigate.follow([self.capture("c", 9899, "1.903521")], self.ref, set())["events"]
        self.assertFalse(cash["rounding"])
        self.assertEqual(vol["percent"], D("-1.01"))
        self.assertTrue(vol["flag"])

    def test_precision_diagnostic_excludes_missing_and_unscaled_cash(self):
        bars, cash, split = self.capture("first")[1]["SPY"]
        cash[min(bars)] = D("0.11")
        _, rows = investigate.findings("SPY", self.ref, bars, cash, split, set())
        result = discrepancies.sensitivity(self.bars, bars, rows, split)["cash"]
        self.assertEqual((result["events"], result["paired"], result["flagged"]), (2, 1, 2))
        self.assertEqual((result["nearest_5dp"], result["truncated_5dp"]), (1, 0))
        self.assertEqual(result["largest_abs_gap_bp"], D(".004"))
        _, rows = investigate.findings("SPY", self.ref, bars, cash, True, set())
        result = discrepancies.sensitivity(self.bars, bars, rows, True)
        self.assertIsNone(result["volume"])
        self.assertIsNone(result["cash"]["largest_abs_gap_bp"])

    def test_only_flagged_volume_is_substituted_and_threshold_is_strict(self):
        days = c.CALENDAR.read_text().splitlines()[:21]
        def bar(volume):
            return (D(10),) * 4 + (D(volume), D(10))
        primary = {day: bar(900000 if i < 9 else 1000000) for i, day in enumerate(days)}
        bars = {day: bar(990000) if i >= 9 else primary[day] for i, day in enumerate(days)}
        bars[days[9]] = bar(800000)
        ref = dict(bars={"SPY": primary}, cash={"SPY": {}})
        _, rows = investigate.findings("SPY", ref, bars, {}, False, set())
        result = discrepancies.sensitivity(primary, bars, rows, False)
        self.assertEqual(result["volume"]["flagged"], 1)
        first, second = result["volume"]["affected_windows"]
        self.assertEqual(first["primary_median_usd"], 10000000)
        self.assertEqual(first["substituted_median_usd"], 9500000)
        self.assertTrue(first["changed_screen"])
        self.assertEqual(second["gap_pct"], 0)
        self.assertFalse(second["changed_screen"])

    def test_withdrawn_extra_payment_is_a_revision_and_can_reappear(self):
        ref = dict(self.ref, cash={"SPY": {}})
        captures = [self.capture("first"), self.capture("second", amount=None), self.capture("third", amount=None)]
        result = investigate.follow(captures, ref, set())
        flag, = investigate.follow(captures[:1], ref, set())["events"]
        follow, = discrepancies.followup([flag], {}, self.bars, False)
        self.assertEqual((follow["changed_since_baseline"], follow["status"]), (True, "withdrawn"))
        event, = result["events"]
        self.assertEqual((event["status"], event["revisions"], event["samples"]), ("withdrawn", 1, 3))
        self.assertIsNone(event["secondary"])
        self.assertEqual(result["comparison"]["SPY"]["cash"], 0)
        self.assertEqual(investigate.follow(captures[:1], ref, set())["comparison"]["SPY"]["cash"], 0)
        captures.append(self.capture("fourth", expired=True))
        event, = investigate.follow(captures, ref, set())["events"]
        self.assertEqual((event["status"], event["last"]), ("outside coverage", "third"))
        captures.append(self.capture("fifth"))
        event, = investigate.follow(captures, ref, set())["events"]
        self.assertEqual((event["status"], event["revisions"], event["samples"]), ("missing event", 2, 4))

    def test_followup_retains_flags_and_distinguishes_unknown_from_unchanged(self):
        first = self.capture("first", 9700)[1]["SPY"]
        _, before = investigate.findings("SPY", self.ref, *first, set())
        flags = [dict(day=d, field=f, **v) for (f, d), v in before.items() if v["flag"]]
        for params, expected in (
            (dict(volume=9700), {"cash": ("review", False), "volume": ("review", False)}),
            (dict(amount="1.903516"), {"cash": ("within threshold", True), "volume": ("within threshold", True)}),
            (dict(split=True, amount=None), {"cash": ("missing event", True), "volume": ("split review", None)}),
            (dict(expired=True), {"cash": ("outside coverage", None), "volume": ("outside coverage", None)}),
        ):
            latest = self.capture("latest", **params)[1]["SPY"]
            _, rows = investigate.findings("SPY", self.ref, *latest, set())
            result = discrepancies.followup(flags, rows, latest[0], latest[2])
            self.assertEqual({r["field"]: (r["status"], r["changed_since_baseline"]) for r in result}, expected)

    def test_corrections_missing_events_splits_and_expiry(self):
        captures = [self.capture("first", 9800), self.capture("second", 10000, None)]
        cash, volume = investigate.follow(captures, self.ref, set())["events"]
        self.assertEqual(cash["status"], "missing event")
        self.assertIsNone(cash["gap"])
        self.assertEqual((volume["original"], volume["revisions"], volume["status"]),
                         (9800, 1, "within threshold"))
        captures.append(self.capture("third", 12000, split=True))
        self.assertEqual(investigate.follow(captures, self.ref, set())["events"][1]["status"], "split review")
        captures.append(self.capture("fourth", expired=True))
        event = investigate.follow(captures, self.ref, set())["events"][1]
        self.assertEqual((event["status"], event["last"], event["samples"]), ("outside coverage", "second", 2))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.pi = fixture.DailyBackupTests()
        self.addCleanup(self.pi.doCleanups)
        self.pi.setUp()
        self.root = self.pi.work / "Market"
        self.pin = self.pi.work / "provider"
        self.pin.mkdir()
        self.enterContext(patch.object(w.q, "ROOT", self.pin))
        self.restic = self.enterContext(patch.object(b, "restic"))
        days = [day for day in c.CALENDAR.read_text().splitlines() if day.startswith("2026-")][:210]
        ref = dict(days=days, cash={s: {} for s in c.SYMBOLS}, bars={s: {
            day: dict(zip(w.q.FIELDS, (2, 3, 1, 2, 100, 2))) for day in days} for s in c.SYMBOLS})
        data = json.dumps(ref).encode()
        (self.pin / "reference.json").write_bytes(data)
        (self.pin / "reference.sha256").write_text(c.sha(data))
        self.stage()

    def stage(self, *, subscriptions=None):
        raw = self.pi.export()
        self.restic.return_value = raw
        history, daily = self.pi.inspect()
        state = dict(history=history, daily=daily, quota=c.read(self.pi.root / ".quota.json"),
                     snapshot=c.sha(raw), digest=c.sha(raw),
                     through="2026-01-03", verified_ids=[c.sha(raw)])
        if subscriptions:
            state["subscriptions"] = subscriptions
        state["replay_checksum"] = b.replay_checksum(state)
        b.save(b.BASE / "collector.json", state)
        b.save(b.BASE / "status.json", dict(collector=dict(ok=True, snapshot=state["snapshot"])))

    def test_delivery_replay_waits_for_evidence_and_checks_live_digest(self):
        w.refresh(self.root)
        report = verify_delivery.verify(self.root)
        self.assertFalse(report["first_delivery_verified"])
        self.assertIsNone(report["pi_export_matched"])
        self.assertEqual(report["daily"], [])
        self.assertFalse(report["launch_comparison_verified"])
        self.assertEqual(report["export_sha256"], w.checkpoint()["digest"])
        with patch.object(b, "run", return_value=b""):
            with self.assertRaisesRegex(b.Failure, "Pi export empty"):
                verify_delivery.verify(self.root, live=True)
        with patch.object(b, "run", return_value=b"newer export"):
            with self.assertRaisesRegex(b.Failure, "Pi export differs"):
                verify_delivery.verify(self.root, live=True)
        fixture.daily.run(self.pi.root)
        self.stage()
        with self.assertRaisesRegex(b.Failure, "warehouse behind"):
            verify_delivery.verify(self.root)
        w.refresh(self.root)
        report = verify_delivery.verify(self.root)
        self.assertTrue(report["first_delivery_verified"])
        self.assertFalse(report["revisions_verified"])
        self.assertEqual(report["daily"][0]["attempts"], 14)
        self.assertEqual(report["daily"][0]["symbols"], 10)

    def test_supplemental_actions_survive_restore_without_inflating_primary_comparisons(self):
        self.pi.activate_actions()
        for day, symbol in [(5, "IEF"), (6, "QQQ")]:
            self.pi.clock = datetime(2026, 1, day, 23, 15, tzinfo=UTC)
            fixture.daily.run(self.pi.root)
            self.pi.advance(240)
            fixture.actions.run(self.pi.root)
            self.stage()
            manifest = w.load(self.root, w.refresh(self.root))
            report = verify_delivery.verify(self.root)
            self.assertEqual(len(manifest["batches"]), 1 + len(report["daily"]))
            self.assertEqual(report["daily"][-1]["rows"]["sources"], 14)
            extra = report["status"]["actions"]
            self.assertEqual(extra["completed"][str(self.pi.clock.date())], symbol)
            supplement = report["supplements"][-1]
            self.assertEqual(supplement["symbol"], symbol)
            self.assertEqual(supplement["daily_receipt_sha256"], report["daily"][-1]["receipt"])
            launch = report["launch_sessions"][day - 5]
            self.assertEqual(launch["primary"], "verified")
            self.assertEqual(launch["supplement"], "verified")
            self.assertEqual(launch["symbol"], symbol)
            self.assertEqual(launch["receipt"], report["daily"][-1]["receipt"])
            self.assertEqual(launch["supplement_receipt"],
                             w.checkpoint()["history"][f"actions/{launch['session']}/receipt.json"])
            self.assertEqual(launch["compared_changes"], None if day == 5 else 0)
            self.assertEqual(report["launch_comparison_verified"], day == 6)
            self.assertEqual(supplement["attempts"], 2)
            self.assertEqual(supplement["primary_and_supplement_attempts"], 16)
            self.assertEqual(supplement["other_utc_day_charges"], 0)
            self.assertEqual(extra["missed"], [])
            self.assertTrue(report["first_delivery_verified"])
            self.assertEqual(report["revisions_verified"], day == 6)
        self.assertEqual(report["daily"][-1]["compared"], 14)
        point = w.checkpoint()
        point["daily"]["actions"]["next_symbol"] = "IEF"
        point["replay_checksum"] = b.replay_checksum(point)
        b.save(b.BASE / "collector.json", point)
        with self.assertRaisesRegex(b.Failure, "supplemental summary"):
            verify_delivery.verify(self.root)

    def test_live_receipt_continuity_across_supplement_and_second_session(self):
        self.pi.activate_actions()
        path = self.pi.work / "previous.json"

        def observe():
            self.stage()
            w.refresh(self.root)
            with patch.object(verify_delivery, "compare_pi"):
                report = verify_delivery.verify(self.root, live=True)
            # The isolated restore evaluates missed dates using the real clock.
            point = w.checkpoint()
            point["daily"]["missed"] = []
            report.update(as_of=self.pi.clock.isoformat(), status=b.daily_status(point, self.pi.clock),
                          pages={"dashboard.html": True, "health.html": True}, pages_match=True,
                          coverage="Clear", monitor_ok=True)
            report["launch_sessions"] = verify_delivery.launch_sessions(
                report["status"], report["daily"], report["supplements"])
            report["commissioning"] = verify_delivery.commissioning(report)
            return report

        def save(report):
            path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

        fixture.daily.run(self.pi.root)
        baseline = observe()
        save(baseline)
        self.pi.advance(240)
        fixture.actions.run(self.pi.root)
        monday = observe()
        result = verify_delivery.continuity(monday, path)
        self.assertEqual(result["retained"], {"daily": 1, "weekly": 1, "supplements": 0})
        self.assertEqual(result["previous_sha256"], c.sha(path.read_bytes()))
        self.assertGreater(monday["daily"][0]["utc_day_charged"], baseline["daily"][0]["utc_day_charged"])
        # After a fresh backup both pages can lag until refresh. Preserve the original
        # incident across JSON key sorting and require both real Boolean verdicts.
        stale = dict(baseline, pages={"health.html": False, "dashboard.html": False}, pages_match=False)
        stale["commissioning"] = verify_delivery.commissioning(stale)
        self.assertEqual(stale["commissioning"]["problems"][:2], ["health.html", "dashboard.html"])
        save(stale)
        self.assertEqual(verify_delivery.continuity(monday, path)["retained"], result["retained"])
        for pages in ({"health.html": False}, {"dashboard.html": 0, "health.html": False},
                      {"health.html": False, "dashboard.html": True}, {"health.html": False, "other": False}):
            save(dict(stale, pages=pages))
            with self.subTest(pages=pages), self.assertRaises(b.Failure):
                verify_delivery.continuity(monday, path)
        save(monday)
        with self.assertRaisesRegex(b.Failure, "earlier live"):
            verify_delivery.continuity(monday, path)
        self.pi.clock = datetime(2026, 1, 6, 23, 15, tzinfo=UTC)
        fixture.daily.run(self.pi.root)
        self.pi.advance(240)
        fixture.actions.run(self.pi.root)
        tuesday = observe()
        self.assertEqual(verify_delivery.continuity(tuesday, path)["retained"]["supplements"], 1)
        for fields in (dict(weekly=[]), dict(launch_sessions=[]), dict(first_delivery_verified=False),
                       dict(revisions_verified=True), dict(pages_match=False), dict(commissioning={"scope": "live"}),
                       dict(daily=[dict(monday["daily"][0], utc_day_charged=0)]),
                       dict(supplements=[dict(monday["supplements"][0], other_utc_day_charges=1)])):
            save(dict(monday, **fields))
            with self.subTest(fields=fields.keys()), self.assertRaises(b.Failure):
                verify_delivery.continuity(tuesday, path)
        save(monday)
        for kind in ("weekly", "daily", "supplements"):
            with self.subTest(kind=kind), patch.dict(tuesday[kind][0], receipt="a" * 64):
                with self.assertRaisesRegex(b.Failure, "Changed"):
                    verify_delivery.continuity(tuesday, path)
        for change in (dict(supplements=[]), dict(pi_export_matched=None), dict(comparison_sha256="b" * 64)):
            with self.assertRaises(b.Failure):
                verify_delivery.continuity(dict(tuesday, **change), path)
        with patch.dict(tuesday["daily"][0], utc_day_charged=1), self.assertRaisesRegex(b.Failure, "Decreased"):
            verify_delivery.continuity(tuesday, path)

    def test_replay_rejects_supplement_completed_after_the_check_started(self):
        self.pi.activate_actions()
        fixture.daily.run(self.pi.root)
        cutoff = self.pi.clock
        self.pi.advance(240)
        fixture.actions.run(self.pi.root)
        self.stage()
        w.refresh(self.root)
        with self.assertRaisesRegex(b.Failure, "supplemental completion time"):
            verify_delivery.verify(self.root, now=cutoff)

    def test_interrupted_first_session_is_a_problem_even_before_the_deadline(self):
        (self.pi.days / "2026-01-05").mkdir()
        self.stage()
        w.refresh(self.root)
        report = verify_delivery.verify(self.root)
        point = w.checkpoint()
        point["daily"]["missed"] = []
        report.update(status=b.daily_status(point, self.pi.clock), monitor_ok=True, coverage="Attention",
                      pages={"dashboard.html": True, "health.html": True})
        launch = verify_delivery.launch_sessions(report["status"], [], [])
        self.assertEqual([(row["session"], row["primary"]) for row in launch],
                         [("2026-01-05", "incomplete"), ("2026-01-06", "waiting")])
        outcome = verify_delivery.commissioning(report)
        self.assertEqual(outcome["status"], "ATTENTION")
        self.assertIn("first_scheduled_delivery", outcome["problems"])
        self.assertNotIn("first_scheduled_delivery", outcome["waiting_for"])

    def test_commissioning_distinguishes_a_pending_supplement_from_a_missed_one(self):
        self.pi.activate_actions()
        for day in (5, 6):
            self.pi.clock = datetime(2026, 1, day, 23, 15, tzinfo=UTC)
            fixture.daily.run(self.pi.root)
            if day == 5:
                self.pi.advance(240)
                fixture.actions.run(self.pi.root)
        self.stage()
        w.refresh(self.root)

        report = verify_delivery.verify(self.root)
        report.update(pages={"dashboard.html": True, "health.html": True}, coverage="Clear", monitor_ok=True)
        point = w.checkpoint()
        # The isolated replay subprocess used today's clock. Evaluate the same verified
        # receipts at the two fixture cutoffs without carrying future missed dates back.
        point["daily"]["missed"] = []

        def check(minute):
            report["status"] = b.daily_status(point, self.pi.clock.replace(minute=minute))
            launch = verify_delivery.launch_sessions(report["status"], report["daily"], report["supplements"])
            self.assertEqual(launch[1]["supplement"], "pending" if minute < 50 else "missed")
            return verify_delivery.commissioning(report)

        early = check(25)
        self.assertEqual(early["status"], "WAITING")
        self.assertEqual(early["scope"], "local_restore")
        self.assertEqual(early["waiting_for"], ["rotating_actions"])
        self.assertEqual(early["pending_action_dates"], ["2026-01-06"])
        late = check(51)
        self.assertEqual(late["status"], "ATTENTION")
        self.assertEqual(late["problems"], ["actions_missed"])
        self.assertEqual(late["pending_action_dates"], [])

    def test_commissioning_identifies_persistent_revision_gaps_and_retains_reviews(self):
        report = dict(pages={"dashboard.html": True, "health.html": True}, coverage="Review",
                      monitor_ok=True, first_delivery_verified=True, revisions_verified=False,
                      launch_comparison_verified=False,
                      pi_export_matched=True, status=dict(review={"2026-01-06": ["SPY-eod.json"]},
                                                         failed=[], missed=[], incomplete=[]),
                      daily=[dict(vintage="2026-01-05", compared=0),
                             dict(vintage="2026-01-06", compared=13),
                             dict(vintage="2026-01-07", compared=14)],
                      supplements=[dict(vintage="2026-01-05", previous=None, compared=0),
                                   dict(vintage="2026-01-16", previous="2026-01-05", compared=1)])
        result = verify_delivery.commissioning(report)
        self.assertEqual(result["status"], "ATTENTION")
        self.assertEqual(result["revision_gap_dates"], ["2026-01-06"])
        self.assertEqual(result["action_revision_gap_dates"], ["2026-01-16"])
        self.assertEqual(result["waiting_for"], [])
        report["daily"][1]["compared"] = 14
        report["supplements"][1]["compared"] = 2
        report["revisions_verified"] = True
        report["launch_comparison_verified"] = True
        result = verify_delivery.commissioning(report)
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["primary_review_dates"], ["2026-01-06"])

    def test_historical_paid_calls_share_ledger_without_expanding_daily_symbols(self):
        self.pi.activate_actions()
        fixture.daily.run(self.pi.root)
        self.pi.advance(240)
        fixture.actions.run(self.pi.root)
        day = str(self.pi.clock.date())
        policy = dict(tier="historian", starts=day, expires="2026-01-06", local_limit=200)
        for i in range(16, 101):
            stamp = (self.pi.clock + timedelta(seconds=7 * (i - 15))).isoformat()
            path = self.pi.root / "calls" / f"{day}-{i:02}"
            c.write(path, c.reservation_bytes(stamp, policy))
        self.stage(subscriptions={day: [policy]})
        w.refresh(self.root)
        report = verify_delivery.verify(self.root)
        self.assertEqual(report["daily"][0]["symbols"], 10)
        self.assertEqual(report["daily"][0]["utc_day_charged"], 101)
        self.assertEqual(report["supplements"][0]["primary_and_supplement_attempts"], 16)
        self.assertEqual(report["supplements"][0]["other_utc_day_charges"], 85)

    def test_delivery_rejects_rehashed_but_incorrect_warehouse(self):
        fixture.daily.run(self.pi.root)
        self.stage()
        manifest = w.load(self.root, w.refresh(self.root))
        weekly, daily = (manifest["batches"][k] for k in (
            "weeks/2026-01-03/receipt.json", "days/2026-01-05/receipt.json"))
        daily["tables"]["bars"]["sha256"] = weekly["tables"]["bars"]["sha256"]
        data = json.dumps(manifest).encode()
        version = c.sha(data)
        w.publish(self.root / (version + ".json"), data)
        (self.root / "CURRENT").write_text(version)
        with self.assertRaisesRegex(b.Failure, "cutoff replay mismatch"):
            verify_delivery.verify(self.root)

    def test_delivery_replays_discrepancy_history_even_with_intact_partitions(self):
        manifest = w.load(self.root, w.refresh(self.root))
        report = verify_delivery.verify(self.root)
        self.assertEqual(report["comparison_sha256"], manifest["reference"])
        self.assertEqual(report["investigation_events"], len(manifest["investigation"]["events"]))
        manifest["investigation"]["comparison"]["SPY"]["cash"] += 1
        data = json.dumps(manifest).encode()
        version = c.sha(data)
        w.publish(self.root / (version + ".json"), data)
        (self.root / "CURRENT").write_text(version)
        with self.assertRaisesRegex(b.Failure, "investigation replay mismatch"):
            verify_delivery.verify(self.root)

    def test_delivery_rejects_extra_rows_hidden_from_every_cutoff(self):
        manifest = w.load(self.root, w.refresh(self.root))
        part = manifest["batches"]["weeks/2026-01-03/receipt.json"]["tables"]["bars"]
        with w.engine() as db:
            source = str(self.root / (part["sha256"] + ".parquet"))
            table = db.execute("FROM read_parquet(?)", [source])
            columns = [field[0] for field in table.description]
            rows = [dict(zip(columns, row)) for row in table.fetchall()]
            rows.append(dict(rows[0], receipt="0" * 64))
            part["sha256"] = w.partition(db, self.root, "bars", rows)["sha256"]
        data = json.dumps(manifest).encode()
        version = c.sha(data)
        w.publish(self.root / (version + ".json"), data)
        (self.root / "CURRENT").write_text(version)
        with self.assertRaisesRegex(b.Failure, "bars partition mismatch"):
            verify_delivery.verify(self.root)

    def test_first_success_after_a_missed_launch_is_not_the_scheduled_first(self):
        self.pi.clock = datetime(2026, 1, 6, 23, 15, tzinfo=UTC)
        fixture.daily.run(self.pi.root)
        self.stage()
        w.refresh(self.root)
        report = verify_delivery.verify(self.root)
        self.assertEqual(report["first_scheduled_session"], "2026-01-05")
        self.assertFalse(report["first_delivery_verified"])
        self.assertEqual(report["daily"][0]["vintage"], "2026-01-06")
        report.update(pages={"dashboard.html": True, "health.html": True}, coverage="Clear", monitor_ok=True)
        outcome = verify_delivery.commissioning(report)
        self.assertIn("first_scheduled_delivery", outcome["problems"])
        self.assertNotIn("first_scheduled_delivery", outcome["waiting_for"])

    def test_publication_needs_current_pages_and_post_backup_monitor(self):
        fixture.daily.run(self.pi.root)
        self.stage()
        version = w.refresh(self.root)
        manifest = w.load(self.root, version)
        now = self.pi.clock.replace(minute=45)
        point = w.checkpoint()
        point["daily"]["missed"] = []
        daily = b.daily_status(point, now)
        job = dict(ok=True, checked=now.replace(minute=37).isoformat(),
                   export_at=now.replace(minute=35).isoformat(), through=point["through"],
                   snapshot=point["snapshot"], daily=daily)
        report = dict(as_of=now.isoformat(), daily=[{}], manifest=version, snapshot=point["snapshot"],
                      status=daily)
        b.save(b.BASE / "status.json", dict(collector=job))
        page = health.panel(manifest, {"collector": job}, now, "OK")
        for name in ("dashboard.html", "health.html"):
            (self.root / name).write_text(page)
        with patch.object(health.alerts, "BASE", b.BASE):
            for minute, expected in [(10, False), (40, True)]:
                b.save(b.BASE / "alerts.json", dict(checked=now.replace(minute=minute).isoformat(),
                                                    daily_active=True, issues=[], sent={}))
                verify_delivery.published(report, self.root)
                self.assertTrue(report["pages_match"])
                self.assertEqual(report["monitor_ok"], expected)
            (self.root / "dashboard.html").write_text(page + "Collector snapshot <code>old</code>")
            verify_delivery.published(report, self.root)
            self.assertFalse(report["pages_match"])
            (self.root / "dashboard.html").write_text(page.replace(point["snapshot"][:12], "old"))
            verify_delivery.published(report, self.root)
            self.assertFalse(report["pages_match"])
            self.assertEqual(report["pages"], {"dashboard.html": False, "health.html": True})

    def test_real_replay_point_in_time_no_stitching(self):
        first = w.refresh(self.root)
        self.assertEqual(first, w.refresh(self.root))
        self.restic.assert_called_once()
        self.assertEqual(self.root.stat().st_mode & 0o077, 0)
        def reply(symbol, kind, *args):
            if kind == "div" and symbol == "SPY" and self.pi.clock.day == 5:
                return 200, None, (b'[{"date":"2026-01-02","currency":"USD","unadjustedValue":0.123456,'
                                   b'"paymentDate":"2026-01-09"}]')
            if kind == "div":
                return 200, None, b"[]"
            return self.pi.reply(symbol, kind, *args)
        self.pi.request.side_effect = reply
        fixture.daily.run(self.pi.root)
        self.stage()
        second = w.refresh(self.root)
        self.assertNotEqual(first, second)
        self.pi.clock = datetime(2026, 1, 6, 23, 15, tzinfo=UTC)
        fixture.daily.run(self.pi.root)
        self.stage()
        third = w.refresh(self.root)
        self.assertNotEqual(second, third)
        replay = verify_delivery.verify(self.root)
        self.assertTrue(replay["revisions_verified"])
        self.assertEqual([d["changed_fields"] for d in replay["daily"]], [0, 2])
        self.assertEqual(replay["launch_sessions"][1]["compared_changes"], 2)
        self.assertEqual([d["rows"]["actions"] for d in replay["daily"]], [1, 0])
        daily = w.load(self.root)["batches"]
        self.assertNotIn("coverage", daily["weeks/2026-01-03/receipt.json"])
        initial = daily["days/2026-01-05/receipt.json"]["coverage"]
        latest = daily["days/2026-01-06/receipt.json"]["coverage"]
        self.assertEqual({(s, k) for s, endpoints in latest.items() for k in endpoints}, set(w.universe.PLAN))
        self.assertEqual(initial, w.load(self.root, second)["batches"]["days/2026-01-05/receipt.json"]["coverage"])
        self.assertEqual(initial["SPY"]["div"], dict(through="2026-01-05", flagged=False,
                                                     comparison="baseline", revisions=0))
        # Only the vanished SPY payment requires review.
        self.assertEqual(latest["SPY"]["div"], dict(through="2026-01-06", flagged=True,
                                                    comparison="compared", revisions=2))
        self.assertFalse(latest["BIL"]["div"]["flagged"])
        self.assertEqual(latest["BIL"]["div"]["revisions"], 0)
        with w.connect(self.root, first) as old:
            self.assertEqual(old.execute("select count(*) from bars").fetchone(), (2,))
        with w.connect(self.root) as db:
            import duckdb
            for table in w.SCHEMA:
                with self.assertRaisesRegex(duckdb.Error, "Unknown stream"):
                    db.execute(f"select count(*) from {table}_at('typo', NULL)").fetchall()
            session_map = db.execute("""
                SELECT symbol, max(session)::VARCHAR FROM bars_at('daily', '2026-01-06 23:30:00+00')
                GROUP BY symbol""").fetchall()
            self.assertEqual(dict(session_map), {s: item["eod"]["through"] for s, item in latest.items()})

            def count(table, stamp):
                return db.execute(f"select count(*) from {table}_at('daily', ?::TIMESTAMPTZ)", [stamp]).fetchone()[0]
            self.assertEqual(count("bars", "2026-01-05 23:15:01+00"), 0)
            self.assertEqual(count("bars", "2026-01-05 23:30:00+00"), 20)
            self.assertEqual(count("sources", "2026-01-05 23:30:00+00"), 14)
            self.assertEqual(count("actions", "2026-01-05 23:30:00+00"), 1)
            self.assertEqual(count("actions", "2026-01-06 23:30:00+00"), 0)
            self.assertEqual(db.execute("select usd, payable::varchar from actions").fetchone(),
                             (D(".123456"), "2026-01-09"))
            self.assertEqual(db.execute("select count(*) from bars where session < '2026-01-01'").fetchone(), (0,))
            self.assertEqual(db.execute("select count(*) from bars where received > completed").fetchone(), (0,))
        self.assertEqual(w.load(self.root)["batches"].keys() & w.load(self.root, first)["batches"].keys(),
                         {"weeks/2026-01-03/receipt.json"})
        self.assertFalse(any(self.pi.secret in p.read_bytes() for p in self.root.iterdir() if p.is_file()))

    def test_investigation_keeps_first_and_latest_receipts_and_rejects_changed_pin(self):
        version = w.refresh(self.root)
        baseline = discrepancies.review(self.root, self.pin, version)
        self.assertEqual(baseline["captures"], 1)
        self.assertIsNone(baseline["followup"])
        self.assertEqual(baseline["baseline"], baseline["latest"])
        fixture.daily.run(self.pi.root)
        self.stage()
        second = w.refresh(self.root)
        result = discrepancies.review(self.root, self.pin, second)
        self.assertEqual(result["checks"][result["baseline"]], baseline["checks"][baseline["baseline"]])
        self.assertEqual(set(result["followup"]), set(c.SYMBOLS))
        latest = result["checks"][result["latest"]]
        self.assertEqual(latest["symbols"]["SPY"]["sessions"], 2)
        self.assertEqual(latest["symbols"]["BIL"]["windows"], 0)
        self.assertEqual(discrepancies.review(self.root, self.pin, version), baseline)
        (self.pin / "reference.json").write_text("{}")
        with self.assertRaises(b.Failure):
            discrepancies.review(self.root, self.pin, second)

    def test_investigation_rejects_truncated_edge_even_when_counts_agree(self):
        version = w.refresh(self.root)
        batch, = w.load(self.root, version)["batches"].values()
        with w.connect(self.root, version) as db:
            db.execute("CREATE TEMP TABLE altered AS FROM sources")
            db.execute("UPDATE altered SET through_date='2026-01-05'")
            db.execute("CREATE OR REPLACE VIEW sources AS FROM altered")
            with self.assertRaisesRegex(b.Failure, "invalid session coverage"):
                discrepancies.read_pair(db, batch["receipt"], "SPY", c.CALENDAR.read_text().splitlines())

    def test_daily_review_after_a_gap_reaches_only_the_revised_symbol(self):
        fixture.daily.run(self.pi.root)
        self.pi.clock = datetime(2026, 1, 7, 23, 15, tzinfo=UTC)

        def revised(symbol, kind, *args):
            code, headers, data = self.pi.reply(symbol, kind, *args)
            if symbol == "QQQ" and kind == "eod":
                bars = json.loads(data)
                next(bar for bar in bars if bar["date"] == "2026-01-05")["volume"] += 50
                data = json.dumps(bars).encode()
            return code, headers, data

        self.pi.request.side_effect = revised
        self.assertEqual(fixture.daily.run(self.pi.root), "review")
        self.stage()
        manifest = w.load(self.root, w.refresh(self.root))
        checked = self.pi.clock.replace(minute=40)
        replay = verify_delivery.verify(self.root)
        self.assertTrue(replay["revisions_verified"])
        self.assertEqual(replay["daily"][1]["previous"], "2026-01-05")
        self.assertFalse(replay["launch_comparison_verified"])
        self.assertEqual(replay["launch_sessions"][1]["session"], "2026-01-06")
        self.assertEqual(replay["launch_sessions"][1]["primary"], "missed")
        self.assertIsNone(replay["launch_sessions"][1]["compared_changes"])
        replay.update(pages={"dashboard.html": True, "health.html": True}, coverage="Review", monitor_ok=True)
        outcome = verify_delivery.commissioning(replay)
        self.assertEqual(outcome["status"], "ATTENTION")
        self.assertIn("launch_comparison", outcome["problems"])
        self.assertEqual(replay["daily"][1]["changed_fields"], 1)
        self.assertIn("2026-01-06", replay["status"]["missed"])
        # The restore subprocess used the wall clock. Recompute its gap list
        # at the fixture's export time, before later sessions could be due.
        point = w.checkpoint()
        point["daily"]["missed"] = fixture.daily_audit.verify(self.pi.root)["missed"]
        daily = b.daily_status(point, checked)
        self.assertEqual(daily["review"], {"2026-01-07": ["QQQ-eod.json"]})
        self.assertEqual(daily["missed"], ["2026-01-06"])
        job = dict(ok=True, checked=checked.isoformat(), export_at=checked.isoformat(),
                   snapshot=manifest["snapshot"], through=manifest["through"], daily=daily)
        html = health.panel(manifest, {"collector": job}, checked, "OK")
        self.assertIn("2026-01-06", html)
        self.assertEqual(html.count(">Current</td>"), 9)
        self.assertEqual(html.count(">Review</td>"), 1)
        self.assertRegex(html, r">QQQ</td><td[^>]*>Review</td><td>2026-01-07</td>"
                               r"<td>Bars only</td><td>1</td><td>Bars</td>")

    def test_bad_restore_does_not_advance_and_tampering_fails_closed(self):
        before = w.refresh(self.root)
        fixture.daily.run(self.pi.root)
        self.stage()
        self.restic.return_value = b"broken"
        with self.assertRaises(b.Failure):
            w.refresh(self.root)
        self.assertEqual((self.root / "CURRENT").read_text().strip(), before)
        next(self.root.glob("*.parquet")).write_bytes(b"damaged")
        with self.assertRaises(b.Failure):
            w.connect(self.root)
        with self.assertRaises(b.Failure):
            w.load(self.root, "../invalid")

    def test_pending_backup_or_bad_pin_and_excess_precision_are_rejected(self):
        with self.assertRaises(b.Failure):
            w.number(D(".12345678901234567"))
        (self.pin / "reference.json").write_text("{}")
        with self.assertRaises(b.Failure):
            w.refresh(self.root)
        b.save(b.BASE / "status.json", dict(collector=dict(ok=False, pending=True)))
        with self.assertRaises(b.Failure):
            w.refresh(self.root)
        self.assertFalse((self.root / "CURRENT").exists())


class PrecisionTests(unittest.TestCase):
    def test_bounds(self):
        for n in ("1e22","-1e22","Infinity","NaN","1e-17"):
            with self.assertRaises(b.Failure):
                w.number(D(n))
        self.assertEqual(w.number(D("9e21")),"9"+"0"*21)
