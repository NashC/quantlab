import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import health as h
import refresh


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 12, 23, tzinfo=UTC)
        base = dict(ok=True, checked=self.now.isoformat())
        self.status = dict(research=base.copy(), collector=dict(**base, through="2026-12-12",
            snapshot="abc", daily=dict(ok=True, status="WAITING"), quality=dict(ok=True, week="2026-12-12", status="CLEAR", incident="review")))
        self.manifest = dict(snapshot="abc", batches={"key": dict(completed=self.now.isoformat())},
                             reference="ref", investigation=dict(latest="key", comparison={}, events=[]))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def verdict(self, alert="OK"):
        return h.health(self.status, self.manifest, self.now, alert)[0]

    def test_unhealthy_and_out_of_date_are_visible(self):
        self.assertEqual(self.verdict(), "Clear")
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
