"""Invented reports for the offline research command center."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab.codec import digest, json_bytes
from quantlab.dashboard.command_center import main, render
from quantlab.study_registration import SYMBOLS
from test_history_audit_dashboard import synthetic_report


def fixture():
    audit = synthetic_report()
    audit.update(marilux_snapshot="c"*64, issuer_sha256="d"*64, pilot_sha256="e"*64)
    audit["funds"]["SPY"]["reference"] = "Marilux paired"
    base = dict(schema=1, start=audit["start"], through=audit["through"])
    study = dict(**base, purpose="study_workflow", status="BLOCKED", issues=["Missing prices"],
                 checks=dict(qualification="Blocked", approval="Waiting", registration="Waiting"),
                 pins=dict(snapshot="c"*64, evidence="d"*64), next_step="Check the original prices.")
    base["research_authorized"] = False
    refresh = dict(**base, purpose="pilot_refresh", status="BLOCKED", expected_sessions=5,
                   capture_through=audit["through"], pilot_sha256="e"*64, issuer_sha256="d"*64,
                   eodhd_snapshot="a"*64, marilux_snapshot="c"*64, blockers=["Review timestamps"], funds={})
    actions = dict(**base, purpose="pilot_actions", status="REVIEW", snapshot_sha256="a"*64,
                   issuer_sha256="d"*64, summary=dict(split_sessions=12, unsupported_split_sessions=12,
                                                     payment_conflicts=1, split_conflicts=0), funds={})
    for symbol in SYMBOLS:
        refresh["funds"][symbol] = dict(closes=5 if symbol != "IEF" else 0, timestamped=False, receipt=None,
                                         capture_complete=symbol != "IEF", returns=audit["funds"][symbol]["paired_returns"])
        payments = dict(issues={}, matched=1, provider_only=[], cash_gaps=[], issuer_window_complete=True)
        actions["funds"][symbol] = dict(receipt_sha256="b"*64, payments=payments,
                                        splits=dict(expected_sessions=4, unsupported_sessions=4, conflicts=[]))
    actions["funds"]["BIL"]["payments"]["issues"]["2024-01-11"] = dict(issuer="2024-01-12", provider=None)
    metrics = dict(return_gap_bp="1.5", volatility_gap_bp="0", drawdown_gap_bp="-2", daily_gaps_over_one_bp=1,
                   worst_daily_gap_bp="3.04", worst_daily_date="2024-01-10")
    identity = digest(json_bytes(audit))
    impact = dict(**base, purpose="price_impact", expected_sessions=5, audit_sha256=identity,
                  direction="EODHD minus reference", funds={
        s: dict(reference=f["reference"], compared=f["compared"], price=metrics if f["compared"] == 5 else None,
                adjusted=dict(metrics, return_gap_bp="0.02") if s == "SPY" else None)
        for s, f in audit["funds"].items()})
    operations = dict(as_of="2024-01-14T15:00:00Z", monitor_ok=True, pi_export_matched=None, pages_match=True,
                      daily=[], pages={"health.html": True, "dashboard.html": True},
                      first_delivery_verified=False, revisions_verified=False, first_scheduled_session="2024-01-16",
                      commissioning=dict(status="WAITING", scope="local_restore", problems=[],
                                         waiting_for=["first_scheduled_delivery"], primary_review_dates=[],
                                         action_review_dates=[], revision_gap_dates=[], action_revision_gap_dates=[]))
    return dict(audit=audit, refresh=refresh, actions=actions, impact=impact, study=study,
                operations=operations, hashes={"audit": identity})


class CommandCenterTests(unittest.TestCase):
    def test_partial_and_local_are_distinct_from_complete_and_live(self):
        data = fixture()
        page = render(**data)
        for value in ("Local restore only", "First scheduled delivery", "0 / 4", "Payment disputes",
                      "2024-01-11 ex-date", "+1.50", "+0.02", "Unavailable · GLD, TLT"):
            self.assertIn(value, page)
        self.assertNotIn("Pi matched restore", page)
        data["operations"] = None
        self.assertIn("No delivery report supplied", render(**data))

    def test_mixed_evidence_and_false_success_are_rejected(self):
        for source, changes in (("refresh", dict(pilot_sha256="0"*64)), ("actions", dict(status="CHECKED")),
                                ("impact", dict(audit_sha256="0"*64)), ("operations", dict(monitor_ok=False)),
                                ("study", dict(pins=dict(snapshot="0"*64))), ("actions", dict(issuer_sha256="f"*64)),
                                ("refresh", dict(status="CHECKED", blockers=[])),
                                ("impact", dict(direction="reverse")), ("operations", dict(revisions_verified=True)),
                                ("refresh", dict(through="2024-01-11"))):
            data = fixture()
            data[source].update(changes)
            with self.subTest(source=source), self.assertRaises(ValueError):
                render(**data)

    def test_reports_are_escaped_and_incomplete_metrics_withheld(self):
        data = fixture()
        data["refresh"]["blockers"] = ["<script>alert(1)</script>"]
        self.assertIn("&lt;script&gt;", render(**data))
        funds = data["impact"]["funds"]
        funds["GLD"]["price"] = funds["SPY"]["price"]
        with self.assertRaisesRegex(ValueError, "GLD"):
            render(**data)

    def test_export_is_exclusive_private_and_checks_the_selected_snapshot(self):
        data = fixture()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        out = root / "view.html"
        args = ["command", "--out", str(out), "--events", str(root)]
        for name in ("audit", "refresh", "actions", "impact", "operations"):
            path = root / name
            path.write_bytes(json_bytes(data[name]))
            args.extend(["--" + name, str(path)])
        with patch("sys.argv", args), patch("builtins.print"), \
                patch("quantlab.dashboard.command_center.workflow", return_value=data["study"]) as check:
            main()
            self.assertEqual(check.call_args.kwargs, {"snapshot": "c"*64})
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)
            with patch("sys.stderr"), self.assertRaises(SystemExit):
                main()
