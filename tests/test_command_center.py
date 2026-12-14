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
                                         waiting_for=["first_scheduled_delivery", "revision_comparison"], primary_review_dates=[],
                                         action_review_dates=[], revision_gap_dates=[], action_revision_gap_dates=[]))
    operations.update(weekly=[], launch_comparison_verified=False, manifest="2"*64, snapshot="3"*64,
                      export_sha256="4"*64, comparison_sha256="5"*64,
                      status=dict(start="2024-01-13", verified=0, latest=None, ok=True, review={},
                                  status="WAITING", expected=None, failed=[], missed=[], incomplete=[]),
                      launch_sessions=[dict(session=f"2024-01-{day}", primary="waiting", receipt=None,
                                            previous=None, compared_changes=None, supplement="inactive",
                                            symbol=None, supplement_receipt=None) for day in (16, 17)])
    return dict(audit=audit, refresh=refresh, actions=actions, impact=impact, study=study,
                operations=operations, hashes={"audit": identity})


def completed_delivery(*, rotating=True):
    ops = fixture()["operations"]
    first, second = (r["session"] for r in ops["launch_sessions"])
    ops.update(as_of=second + "T23:55:00Z", first_delivery_verified=True,
               launch_comparison_verified=True, revisions_verified=True)
    ops["status"].update(status="CLEAR", expected=second, latest=second, verified=2)
    ops["commissioning"].update(status="VERIFIED", waiting_for=[])
    if rotating:
        ops["status"]["actions"] = dict(start=first, completed={}, review={}, failed=[], missed=[], next_symbol="IWM")
    for n, (point, symbol) in enumerate(zip(ops["launch_sessions"], ("IEF", "QQQ"))):
        day = point["session"]
        prior = first if n else None
        receipt, extra = str(n)*64, str(n+8)*64
        ops["daily"].append(dict(vintage=day, flags=[], receipt=receipt, previous=prior,
                                 completed=day+"T23:16:00Z", compared=14*n, changed_fields=0, symbols=10,
                                 attempts=14, retries=0, utc_day_charged=16 if rotating else 14))
        point.update(primary="verified", receipt=receipt, previous=prior, compared_changes=0 if n else None)
        if rotating:
            ops["supplements"].append(dict(vintage=day, flags=[], receipt=extra, previous=None,
                                           completed=day+"T23:40:00Z", compared=0, changed_fields=0,
                                           symbol=symbol, daily_receipt_sha256=receipt, attempts=2, retries=0,
                                           primary_and_supplement_attempts=16, other_utc_day_charges=0))
            ops["status"]["actions"]["completed"][day] = symbol
            point.update(supplement="verified", symbol=symbol, supplement_receipt=extra)
    return ops


def flagged_delivery():
    d = completed_delivery()
    day = d["first_scheduled_session"]
    d["daily"][0]["flags"] = d["status"]["review"][day] = ["IEF-eod.json"]
    d["supplements"][0]["flags"] = d["status"]["actions"]["review"][day] = ["IEF-div.json", "IEF-eod.json"]
    d["commissioning"].update(primary_review_dates=[day], action_review_dates=[day])
    return d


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
        ops = data["operations"] = completed_delivery(rotating=False)
        first = ops["first_scheduled_session"]
        second = ops["daily"][1]
        self.assertIn("Local restore only · <b>Verified", render(**data))
        for changes in (dict(previous=None), dict(symbols=9), dict(compared=13), dict(vintage=first)):
            ops["daily"][1] = dict(second, **changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "commissioning"):
                render(**data)

    def test_launch_cannot_substitute_a_later_session_or_claim_unobserved_changes(self):
        data = fixture()
        ops = data["operations"]
        launch = ops["launch_sessions"]
        self.assertIn("First scheduled delivery", render(**data))
        for field, value in (("session", "2024-01-18"), ("compared_changes", 0), ("receipt", "a" * 64)):
            with patch.dict(launch[1], {field: value}), self.assertRaisesRegex(ValueError, "[Ll]aunch"):
                render(**data)
        ops["launch_comparison_verified"] = True
        with self.assertRaisesRegex(ValueError, "launch comparison"):
            render(**data)

    def test_rotating_receipt_must_match_day_symbol_and_primary(self):
        data = fixture()
        ops = data["operations"]
        day = "2024-01-16"
        batch = dict(vintage=day, previous=None, symbols=10, completed=day + "T23:15:00Z",
                     changed_fields=0, compared=0, receipt="a"*64, flags=[], attempts=14, retries=0, utc_day_charged=16)
        extra = dict(vintage=day, previous=None, symbol="IEF", receipt="b"*64, compared=0, changed_fields=0,
                     flags=[], attempts=2, retries=0, primary_and_supplement_attempts=16, other_utc_day_charges=0,
                     daily_receipt_sha256=batch["receipt"], completed=day + "T23:20:00Z")
        first = dict(session=day, primary="verified", previous=None, receipt=batch["receipt"],
                     compared_changes=None, supplement="verified", symbol="IEF", supplement_receipt=extra["receipt"])
        second = dict(session="2024-01-17", primary="waiting", previous=None, receipt=None,
                      compared_changes=None, supplement="no_primary", symbol=None, supplement_receipt=None)
        actions = dict(completed={day: "IEF"}, failed=[], missed=[], start=day, next_symbol="QQQ", review={})
        ops.update(as_of=day + "T23:21:00Z", first_delivery_verified=True, launch_comparison_verified=False,
                   daily=[batch], supplements=[extra], launch_sessions=[first, second],
                   status=dict(start=day, expected=None, status="CLEAR", ok=True, review={},
                               verified=1, latest=day, failed=[], incomplete=[], missed=[], actions=actions))
        ops["commissioning"]["waiting_for"] = ["revision_comparison"]
        self.assertIn("Revision comparison", render(**data))
        for target, change in ((first, dict(symbol="QQQ")), (first, dict(supplement_receipt=None)),
                               (extra, dict(daily_receipt_sha256="c"*64)), (extra, dict(previous=day)),
                               (extra, dict(completed=day + "T23:30:00Z")), (ops, dict(supplements=[])),
                               (batch, dict(completed=day + "T23:14:59Z")), (extra, dict(compared=1)),
                               (batch, dict(changed_fields=1)), (batch, dict(compared=False)),
                               (batch, dict(completed=day + "T23:21:00Z"))):
            with self.subTest(change=change), patch.dict(target, change), self.assertRaises(ValueError):
                render(**data)

        # A full second primary comparison may finish before its action supplement.
        tomorrow = second["session"]
        next_batch = dict(batch, vintage=tomorrow, previous=day, completed=tomorrow + "T23:15:00Z",
                          compared=14, receipt="c"*64)
        ops["daily"].append(next_batch)
        ops["status"].update(verified=2, latest=tomorrow, expected=day)
        ops.update(as_of=tomorrow + "T23:21:00Z", launch_comparison_verified=True, revisions_verified=True)
        second.update(primary="verified", receipt=next_batch["receipt"], previous=day, compared_changes=0,
                      supplement="pending")
        state = ops["commissioning"]
        state.update(pending_action_dates=[tomorrow], waiting_for=["rotating_actions"])
        self.assertIn("Rotating actions", render(**data))
        with patch.dict(state, status="VERIFIED", pending_action_dates=[], waiting_for=[]):
            with self.assertRaisesRegex(ValueError, "pending"):
                render(**data)

        next_extra = dict(extra, vintage=tomorrow, symbol="QQQ", completed=tomorrow + "T23:20:00Z",
                          receipt="d"*64, daily_receipt_sha256=next_batch["receipt"])
        ops["supplements"].append(next_extra)
        actions["completed"][tomorrow] = next_extra["symbol"]
        actions["next_symbol"] = "IWM"
        second.update(supplement="verified", symbol="QQQ", supplement_receipt=next_extra["receipt"])
        state.update(status="VERIFIED", pending_action_dates=[], waiting_for=[])
        self.assertIn("Local restore only · <b>Verified", render(**data))
        with patch.dict(second, compared_changes=None), self.assertRaisesRegex(ValueError, "Launch"):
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
