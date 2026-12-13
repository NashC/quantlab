import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import health as h
import refresh


def coverage_example():
    """A first daily receipt, a later backup and the page generated after it."""
    day = "2026-12-14"
    key = f"days/{day}/receipt.json"
    coverage = {}
    for symbol, kind in h.w.universe.PLAN:
        coverage.setdefault(symbol, {})[kind] = dict(
            through=day, comparison="baseline", revisions=0, flagged=False)
    batch = dict(completed=day + "T23:23:00+00:00", coverage=coverage)
    pairs = {symbol: dict(through="2026-12-11", sessions=230, returns=229, closes=0, return_gaps=0,
                          decisions=6 if symbol == "SPY" else 0, changed=0, windows=28, screens=0,
                          split=False, cash=0, precision_matches=0) for symbol in ("SPY", "BIL")}
    manifest = dict(snapshot="a" * 64, batches={key: batch}, reference="b" * 64,
                    investigation=dict(latest=key, comparison=pairs, events=[]))
    base = dict(ok=True, checked=day + "T23:38:00+00:00")
    daily = dict(ok=True, status="CLEAR", expected=day, latest=day, start="2026-12-12",
                 verified=1, missed=[], failed=[], incomplete=[], review={})
    collector = dict(**base, through="2026-12-12", snapshot=manifest["snapshot"],
                     export_at=day + "T23:35:00+00:00", daily=daily,
                     quality=dict(ok=True, week="2026-12-12", through="2026-12-11", status="CLEAR"))
    return manifest, dict(research=base, collector=collector), datetime(2026, 12, 14, 23, 45, tzinfo=UTC)


def reference_example(status, now):
    due = h.b.reference_due(now)
    job = status["research"]
    job.update(snapshot="c" * 64, restored=now.isoformat())
    rows = {name: dict(series=name, observed=due.isoformat(), receipt=letter * 64,
                       last=due.date().isoformat(), changed=0, removed=0, rows=230,
                       flags=[], state="Verified") for name, letter in (("curve", "d"), ("bills", "e"))}
    job["references"] = dict(ok=True, captures=2, due=due.isoformat(), series=rows, snapshot=job["snapshot"])


class DailyCoverageTests(unittest.TestCase):
    def setUp(self):
        self.manifest, self.status, self.now = coverage_example()
        self.job = self.status["collector"]
        self.daily = self.job["daily"]
        self.batch = self.manifest["batches"][self.manifest["investigation"]["latest"]]
        self.sources = self.batch["coverage"]

    def panel(self):
        return h.panel(self.manifest, self.status, self.now, "OK")

    def test_status_read_suppresses_unconfirmed_references(self):
        reference_example(self.status, self.now)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "status.json"
        path.write_text(json.dumps(self.status))
        with patch.object(h.b, "BASE", root):
            for checkpoint in (None, "{}"):
                if checkpoint is not None:
                    (root / "research.json").write_text(checkpoint)
                self.status = h.read(path)
                self.assertIn("restore replay unavailable", self.panel())
                self.assertNotIn("Treasury bills", self.panel())
                self.assertIn("Daily ETF coverage", self.panel())

    def test_restored_references_have_separate_status_and_fail_closed(self):
        reference_example(self.status, self.now)
        self.assertIn(">Clear</b>", self.panel())
        self.assertIn("Treasury bills", self.panel())
        report = self.status["research"]["references"]
        report["series"]["curve"].update(state="Review", flags=["<unsafe>"])
        self.assertIn(">Review</b>", self.panel())
        self.assertIn("&lt;unsafe&gt;", self.panel())
        report["series"]["curve"]["state"] = "Failed"
        self.assertIn(">Attention</b>", self.panel())
        report["snapshot"] = "wrong"
        self.assertIn("restore replay unavailable", self.panel())
        self.assertNotIn("Treasury bills", self.panel())
        self.assertIn("Daily ETF coverage", self.panel())

    def test_first_capture_and_separate_clocks(self):
        html = self.panel()
        self.assertIn(">Clear</b>", html)
        self.assertEqual(html.count(">Baseline</td>"), 10)
        self.assertEqual(html.count(">Current</td>"), 10)
        self.assertEqual(html.count(">Bars only</td>"), 8)
        self.assertEqual(html.count(">Bars + dividends + splits</td>"), 2)
        for heading, value in (("Expected at export", "2026-12-14"), ("Daily capture", "18:23"),
                               ("Export started", "18:35"), ("Backup check", "18:38"),
                               ("Page generated", "18:45")):
            self.assertIn(value, html.split(heading, 1)[1][:48])

    def test_missed_day_then_recovery_preserves_gap(self):
        self.daily.update(status="MISSED", expected="2026-12-15", missed=["2026-12-15"])
        self.now += timedelta(days=1)
        self.job.update(checked=self.now.isoformat(), export_at=self.now.isoformat())
        self.status["research"]["checked"] = self.now.isoformat()
        self.assertEqual(self.panel().count(">Missed</td>"), 10)
        self.assertIn(">Attention</b>", self.panel())
        day = "2026-12-16"
        manifest, _, _ = coverage_example()
        current = manifest["batches"][manifest["investigation"]["latest"]]
        current["completed"] = day + "T23:25:00+00:00"
        for sources in current["coverage"].values():
            for source in sources.values():
                source.update(through=day, comparison="compared")
        self.manifest["batches"][f"days/{day}/receipt.json"] = current
        self.now += timedelta(days=1)
        self.job.update(checked=self.now.isoformat(), export_at=self.now.isoformat())
        self.status["research"]["checked"] = self.now.isoformat()
        self.daily.update(status="CLEAR", expected=day, latest=day, verified=2)
        html = self.panel()
        self.assertIn(">Review</b>", html)
        self.assertIn("Daily missed · 2026-12-15", html)
        self.assertEqual(html.count(">Current</td>"), 10)
        self.assertEqual(html.count(">2026-12-16</td>"), 10)
        self.assertEqual(html.split("</table>", 1)[0].count(">0</td>"), 10)

    def test_stale_backup_and_lagging_warehouse(self):
        html = h.panel(self.manifest, self.status, self.now + timedelta(hours=2), "OK")
        self.assertEqual(html.count(">Stale</td>"), 10)
        self.assertIn(">Attention</b>", html)
        self.job.update(snapshot="c" * 64)
        self.daily.update(latest="2026-12-15", expected="2026-12-15", status="REVIEW",
                          review={"2026-12-15": ["TLT-eod.json"]})
        html = self.panel()
        self.assertIn(">Behind</strong>", html)
        self.assertEqual(html.count(">Stale</td>"), 10)
        self.assertEqual(html.count(">2026-12-14</td>"), 10)
        self.assertNotIn(">Review</td>", html)
        self.assertIn("2026-12-15 · TLT-eod", html)

    def test_flagged_endpoints_and_limited_overlap(self):
        for sources in self.sources.values():
            for source in sources.values():
                source.update(comparison="compared")
        self.sources["BIL"]["div"].update(flagged=True, revisions=2)
        self.sources["QQQ"]["eod"].update(flagged=True, comparison="insufficient_overlap")
        self.daily.update(status="REVIEW", review={"2026-12-14": ["BIL-div.json", "QQQ-eod.json"]})
        html = self.panel()
        self.assertEqual(html.count(">Review</td>"), 2)
        self.assertIn(">2</td><td>Dividends</td>", html)
        self.assertIn(">0 · limited overlap</td><td>Bars</td>", html)
        self.assertIn(">Review</b>", html)

    def test_history_collapses_and_keeps_every_gap(self):
        self.daily["start"] = "2026-12-08"
        self.daily["missed"] = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
        html = self.panel()
        self.assertIn('<details class="mh-notes"><summary>4 coverage notes', html)
        for day in self.daily["missed"]:
            self.assertIn("Daily missed · " + day, html)
        self.assertIn(">Review</b>", html)

    def test_missing_monitor_metadata_does_not_look_current(self):
        del self.daily["review"]
        html = self.panel()
        self.assertNotIn(">Current</td>", html)
        self.assertIn(">Attention</b>", html)

    def test_missing_clocks_or_damaged_coverage_prevent_current_labels(self):
        for container, key in ((self.job, "export_at"), (self.batch, "completed"), (self.batch, "coverage")):
            with self.subTest(key=key), patch.dict(container, {key: None}):
                html = self.panel()
                self.assertIn(">Attention</b>", html)
                self.assertNotIn(">Current</td>", html)

    def test_absent_actions_late_bar_and_legacy_manifest(self):
        del self.sources["SPY"]["div"]
        self.sources["EFA"]["eod"]["through"] = "2026-12-11"
        html = self.panel()
        self.assertIn(">Attention</b>", html)
        self.assertIn(">Bars + splits · incomplete</td>", html)
        self.assertIn(">Stale</td><td>2026-12-11</td>", html)
        self.assertEqual(html.count(">Current</td>"), 8)
        del self.batch["coverage"]
        html = self.panel()
        self.assertIn(">Attention</b>", html)
        self.assertNotIn(">Current</td>", html)

    def test_more_recent_deadline_requires_new_evidence_without_inventing_a_miss(self):
        # The backup was taken one hour before the next session was due.
        deadline = datetime(2026, 12, 15, 23, 35, tzinfo=UTC)
        export = (deadline - timedelta(hours=1)).isoformat()
        self.job.update(export_at=export, checked=export)
        self.status["research"]["checked"] = export
        self.now = deadline - timedelta(seconds=1)
        self.assertEqual(self.panel().count(">Current</td>"), 10)
        self.now = deadline
        html = self.panel()
        self.assertEqual(html.count(">Stale</td>"), 10)
        self.assertIn("2026-12-15 session is now due", html)
        self.assertIn(">Attention</b>", html)
        self.assertNotIn("Daily missed", html)

    def test_known_early_failure_remains_failed_after_deadline(self):
        self.now += timedelta(days=1)
        export = self.now.replace(minute=30).isoformat()
        self.job.update(export_at=export, checked=export)
        self.daily.update(status="FAILED", failed=["2026-12-15"])
        self.assertEqual(self.panel().count(">Failed</td>"), 10)

    def test_unverified_counts_clock_order_and_calendar_are_visible(self):
        for container, override in (
            (self.job, {"export_at": "2026-12-14T23:40:00+00:00"}),
            (self.batch, {"completed": "2026-12-14T23:42:00+00:00"}),
            (self.batch, {"completed": "2026-12-11T23:23:00+00:00"}),
            (self.daily, {"verified": 2}),
            (self.daily, {"start": "2026-12-11"}),  # Omitted a session due at export.
        ):
            with self.subTest(override=override), patch.dict(container, override):
                self.assertEqual(self.panel().count(">Unavailable</td>"), 10)
                self.assertIn(">Attention</b>", self.panel())
        with patch.object(h.c, "CALENDAR_SHA256", "invalid"):
            self.assertIn(">Attention</b>", self.panel())
            self.assertNotIn(">Current</td>", self.panel())

    def test_conflicting_flags_affect_only_the_disputed_etf(self):
        self.daily.update(status="REVIEW", review={"2026-12-14": ["SPY-div.json"]})
        self.sources["SPY"]["splits"]["flagged"] = True
        html = self.panel()
        self.assertEqual(html.count(">Current</td>"), 9)
        self.assertEqual(html.count(">Conflicting flags</td>"), 1)
        self.assertIn(">Attention</b>", html)

    def test_failed_capture_never_uses_older_bars_as_current(self):
        self.now += timedelta(days=1)
        self.job.update(export_at=self.now.isoformat(), checked=self.now.isoformat())
        self.status["research"]["checked"] = self.now.isoformat()
        for state in ("FAILED", "INCOMPLETE"):
            self.daily.update(status=state, expected="2026-12-15", **{state.lower(): ["2026-12-15"]})
            html = self.panel()
            self.assertEqual(html.count(f">{state.title()}</td>"), 10)
            self.assertEqual(html.count(">2026-12-14</td>"), 10)
            self.assertIn(">Attention</b>", html)
            self.daily[state.lower()] = []


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 12, 23, tzinfo=UTC)
        base = dict(ok=True, checked=self.now.isoformat())
        self.status = dict(research=base.copy(), collector=dict(**base, through="2026-12-12",
            snapshot="abc", export_at=self.now.isoformat(),
            daily=dict(ok=True, status="WAITING", start="2026-12-12", verified=0, expected=None, latest=None,
                                       missed=[], incomplete=[], failed=[], review={}),
            quality=dict(ok=True, week="2026-12-12", status="CLEAR", incident="review")))
        self.manifest = dict(snapshot="abc", batches={"key": dict(completed=self.now.isoformat())},
                             reference="ref", investigation=dict(latest="key", comparison={}, events=[]))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def verdict(self, alert="OK"):
        return h.health(self.status, self.manifest, self.now, alert)[0]

    def test_unhealthy_and_out_of_date_are_visible(self):
        self.assertEqual(self.verdict(), "Clear")
        self.assertEqual(h.panel(self.manifest, self.status, self.now, "OK").count(">Waiting</td>"), 10)
        self.assertEqual(self.verdict("Stale monitor"), "Attention")
        self.status["collector"]["quality"]["status"] = "REVIEW"
        self.assertEqual(self.verdict(), "Review")
        self.status["collector"]["daily"]["status"] = "MISSED"
        self.assertEqual(self.verdict(), "Attention")
        self.status["collector"]["daily"]["status"] = "WAITING"
        self.manifest["snapshot"] = "different"
        self.assertEqual(self.verdict(), "Attention")
        self.manifest["snapshot"] = "abc"
        self.status["research"].update(pending=True)
        self.assertEqual(self.verdict(), "Attention")
        self.status["research"].pop("pending")
        self.now += timedelta(minutes=101)
        self.assertEqual(self.verdict(), "Attention")

    def test_malformed_status_does_not_leave_a_stale_success_page(self):
        page = h.panel(self.manifest, {"collector": None}, self.now, "OK")
        self.assertIn("Attention", page)
        self.assertIn("Unavailable", page)

    def test_pin_template_and_escape_incidents(self):
        html = '<html><head></head><main><section id="overview">Research results</section></main></html>'
        h.select(self.root, html)
        for message in ("OK", "<script>bad</script>"):
            page = h.update(self.root, self.manifest, self.status, self.now, message)
            text = page.read_text()
            self.assertEqual(text.count('id="market-health"'), 1)
            self.assertIn("Research results", text)
            self.assertNotIn("<script>", text)
            self.assertEqual(page.stat().st_mode & 0o077, 0)
        self.assertIn("&lt;script&gt;", text)
        with self.assertRaises(ValueError):
            h.select(self.root, "<html>unrecognized</html>")
        (self.root / ((self.root / "DEVELOPMENT").read_text() + ".html")).write_text("changed")
        with self.assertRaises(h.b.Failure):
            h.update(self.root, self.manifest, self.status, self.now, "OK")

    def test_guarded_upgrade_preserves_data_and_rejects_changed_pins_or_warehouse_failure(self):
        old = ('<head></head><section id="overview">old</section>'
               '<script type="application/json" id="data">{"run":"demo","wealth":[1,2]}</script>')
        new = old.replace("old", "new")
        args = self.root, self.manifest, self.status, self.now, "OK"
        page = h.update(*args, replacement=old)
        digest, _ = h.pinned(self.root)
        before = page.read_bytes()
        for candidate, expected in ((new, "0" * 64), (new.replace("[1,2]", "[2,3]"), digest),
                                    (new.replace("demo", "other"), digest)):
            with self.assertRaises(h.b.Failure):
                h.update(*args, replacement=candidate, expect_pin=expected)
        with self.assertRaises(h.b.Failure):
            h.update(self.root, None, *args[2:], replacement=new)
        self.assertEqual(h.pinned(self.root), (digest, old))
        self.assertEqual(before, page.read_bytes())
        h.update(*args, replacement=new, expect_pin=digest)
        self.assertEqual(h.pinned(self.root)[1], new)
        h.update(*args)
        self.assertIn(">new</section>", page.read_text())

    def test_failed_publish_restores_previous_pin_without_rewriting_it(self):
        old = '<head></head><section id="overview">old</section>'
        args = self.root, self.manifest, self.status, self.now, "OK"
        page = h.update(*args, replacement=old)
        original = page.read_bytes()
        inode = (self.root / "DEVELOPMENT").stat().st_ino
        replace = h.os.replace

        def fail_page(src, dst):
            if dst == page:
                raise OSError("simulated publication failure")
            replace(src, dst)

        with patch.object(h.os, "replace", side_effect=fail_page), self.assertRaises(OSError):
            h.update(*args, replacement=old.replace("old", "new"))
        self.assertEqual(page.read_bytes(), original)
        self.assertEqual(h.pinned(self.root)[1], old)
        self.assertEqual((self.root / "DEVELOPMENT").stat().st_ino, inode)

    def test_refresh_fault_renders_unavailable_without_exposing_exception(self):
        with patch.object(h.w, "ROOT", self.root), patch.object(h.b, "BASE", self.root), \
             patch.object(h.w, "refresh", side_effect=ValueError("sensitive")), \
             patch.object(h.alerts, "report", return_value="OK"), patch.object(refresh.os, "umask"), \
             patch("sys.stderr"):
            self.assertEqual(refresh.main(), 1)
        html = (self.root / "health.html").read_text()
        self.assertIn("Attention", html)
        self.assertIn("Unavailable", html)
        self.assertNotIn("sensitive", html)
