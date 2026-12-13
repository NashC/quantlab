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
    audit["funds"]["BIL"].update(action_basis="BLOCKED", matched_payment_dates=0,
        payment_issues={"2024-01-11": dict(issuer="2024-01-12", provider=None, reason="missing_payment_date")})
    base = dict(schema=1, start=audit["start"], through=audit["through"])
    study = dict(**base, purpose="study_workflow", status="BLOCKED", issues=["Missing prices"],
                 checks=dict(qualification="Blocked", approval="Waiting", registration="Waiting"),
                 pins=dict(snapshot="c"*64, evidence="d"*64), next_step="Check the original prices.")
    base["research_authorized"] = False
    refresh = dict(**base, purpose="pilot_refresh", status="BLOCKED", expected_sessions=5,
                   observed_through=audit["through"], capture_sessions=5,
                   capture_through=audit["through"], pilot_sha256="e"*64, issuer_sha256="d"*64,
                   eodhd_snapshot="a"*64, marilux_snapshot="c"*64, blockers=[*audit["pilot_blockers"], "Review timestamps"], funds={})
    actions = dict(**base, purpose="pilot_actions", status="REVIEW", snapshot_sha256="a"*64,
                   issuer_sha256="d"*64, source_issues=[], summary=dict(split_sessions=12, unsupported_split_sessions=12,
                                                     amount_differences=1, payment_corroborated=0,
                                                     payment_conflicts=1, split_conflicts=0), funds={})
    for symbol in SYMBOLS:
        refresh["funds"][symbol] = dict(closes=5 if symbol != "IEF" else 0, timestamped=False, receipt=None,
                                         missing_sessions=5 if symbol == "IEF" else 0,
                                         gaps=[dict(sessions=5)] if symbol == "IEF" else [],
                                         capture_complete=symbol != "IEF", returns=audit["funds"][symbol]["paired_returns"])
        payments = dict(issues={}, matched=1, provider_only=[], issuer_only=[], amount_differences={},
                        cash_gaps=[], issuer_window_complete=True)
        actions["funds"][symbol] = dict(receipt_sha256="b"*64, payments=payments,
                                        provider_flags=dict(receipt_review=False, flagged_responses=[]),
                                        splits=dict(expected_sessions=4, unsupported_sessions=4, conflicts=[]))
    actions["funds"]["BIL"]["payments"].update(matched=0, issues={
        "2024-01-11": dict(issuer="2024-01-12", provider=None, reason="missing_payment_date")})
    actions["funds"]["SPY"]["payments"]["amount_differences"]["2024-01-11"] = dict(issuer="0.5", provider="0.50001")
    metrics = dict(return_gap_bp="1.5", volatility_gap_bp="0", drawdown_gap_bp="-2", daily_gaps_over_one_bp=1,
                   worst_daily_gap_bp="3.04", worst_daily_date="2024-01-10")
    identity = digest(json_bytes(audit))
    impact = dict(**base, purpose="price_impact", expected_sessions=5, audit_sha256=identity,
                  summary=dict(price_funds=8, adjusted_funds=1, incomplete_price_funds=2),
                  direction="EODHD minus reference", funds={
        s: dict(reference=f["reference"], compared=f["compared"], price=metrics if f["compared"] == 5 else None,
                adjusted=dict(metrics, return_gap_bp="0.02") if s == "SPY" else None)
        for s, f in audit["funds"].items()})
    operations = dict(as_of="2024-01-14T15:00:00Z", monitor_ok=True, pi_export_matched=None, pages_match=True,
                      daily=[], supplements=[], coverage="Clear", pages={"health.html": True, "dashboard.html": True},
                      first_delivery_verified=False, revisions_verified=False, first_scheduled_session="2024-01-16",
                      commissioning=dict(status="WAITING", scope="local_restore", problems=[], pending_action_dates=[],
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

    def test_payment_terms_and_diagnostic_totals_are_reconciled(self):
        data = fixture()
        self.assertIn("$0.00001 per share", render(**data))
        data["actions"]["funds"]["BIL"]["payments"]["issues"]["2024-01-11"]["provider"] = "2024-01-12"
        with self.assertRaisesRegex(ValueError, "payment"):
            render(**data)
        for source, key in (("impact", "adjusted_funds"), ("actions", "amount_differences"),
                            ("actions", "split_conflicts"), ("actions", "payment_corroborated")):
            data = fixture()
            data[source]["summary"][key] += 1
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "totals"):
                render(**data)

    def test_capture_and_daily_gap_cannot_silently_disappear(self):
        data = fixture()
        data["refresh"]["funds"]["IEF"]["capture_complete"] = True
        with self.assertRaisesRegex(ValueError, "capture"):
            render(**data)
        for changes in (dict(worst_daily_date="2024-01-13"), dict(worst_daily_gap_bp="1.0"),
                        dict(daily_gaps_over_one_bp=0), dict(volatility_gap_bp=None)):
            data = fixture()
            data["impact"]["funds"]["SPY"]["adjusted"].update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "impact"):
                render(**data)

    def test_zip_timestamp_must_be_after_actual_close(self):
        data = fixture()
        stamp = "2024-01-12T21:01:00Z"
        receipt = dict(raw_utc=stamp, adjusted_utc=stamp, time_source="owner", acquisition_sha256="a"*64)
        data["refresh"]["funds"]["SPY"].update(timestamped=True, receipt=receipt)
        self.assertIn("1 with ZIP timestamps", render(**data))
        receipt["adjusted_utc"] = "2024-01-12T20:59:00Z"
        with self.assertRaisesRegex(ValueError, "timestamps"):
            render(**data)

    def test_delivery_requires_distinct_sessions_and_complete_comparisons(self):
        data = fixture()
        ops = data["operations"]
        first = ops["first_scheduled_session"]
        second = dict(vintage="2024-01-17", previous=first, symbols=10, compared=14)
        ops.update(as_of="2024-01-18T10:00:00Z", revisions_verified=True, first_delivery_verified=True,
                   daily=[dict(vintage=first, previous=None, symbols=10), second])
        ops["commissioning"].update(status="VERIFIED", waiting_for=[])
        self.assertIn("Local restore only · <b>Verified", render(**data))
        for changes in (dict(previous=None), dict(symbols=9), dict(compared=13), dict(vintage=first)):
            ops["daily"][1] = dict(second, **changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "commissioning"):
                render(**data)

    def test_launch_cannot_substitute_a_later_session_or_claim_unobserved_changes(self):
        data = fixture()
        ops = data["operations"]
        launch = [dict(session=f"2024-01-{day}", primary="waiting", receipt=None, previous=None,
                       compared_changes=None) for day in (16, 17)]
        ops.update(launch_sessions=launch, launch_comparison_verified=False)
        self.assertIn("First scheduled delivery", render(**data))
        for field, value in (("session", "2024-01-18"), ("compared_changes", 0), ("receipt", "a" * 64)):
            with patch.dict(launch[1], {field: value}), self.assertRaisesRegex(ValueError, "[Ll]aunch"):
                render(**data)
        ops["launch_comparison_verified"] = True
        with self.assertRaisesRegex(ValueError, "launch comparison"):
            render(**data)

    def test_reports_are_escaped_and_incomplete_metrics_withheld(self):
        data = fixture()
        data["refresh"]["blockers"].append("<script>alert(1)</script>")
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
