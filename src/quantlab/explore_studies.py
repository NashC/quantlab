"""P18. Freeze matched questions before scoring and keep monitoring separate from execution."""

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import fcntl
from html import escape
import json
import os
import time
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

import duckdb

from quantlab import explore_attribution, explore_inputs, explore_readiness, explore_studio, explore_variants
from quantlab import explore_audit, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.records import _sync, record


def plans():
    """Fixed starting weights in percent. The nested 2025 window is for readiness only."""
    alternatives = {
        "gold": ("Gold funded from bills", {"SPY": "80", "BIL": "10", "GLD": "10"}),
        "nasdaq": ("Nasdaq tilt funded from SPY", {"SPY": "65", "BIL": "20", "QQQ": "15"}),
        "international": ("Developed markets funded from SPY", {"SPY": "65", "BIL": "20", "EFA": "15"}),
    }
    return {
        key + suffix: dict(name=title + suffix, start=start, through="2025-12-31", starting_cash_usd="10000",
                           fee_bp="5", benchmark=dict(weights={"SPY": "80", "BIL": "20"}, frequency="buy_and_hold"),
                           portfolio=dict(weights=dict(weights), frequency="buy_and_hold"))
        for suffix, start in (("", "2015-12-31"), ("-2025", "2024-12-31"))
        for key, (title, weights) in alternatives.items()
    }


def arguments(actions):
    parser = actions.add_parser("studies", help="Monitor P18 inputs or run and verify the matched comparisons")
    steps = parser.add_subparsers(dest="step", required=True)
    for step, help_text in (("check", "Refresh dataset readiness without running portfolios"),
                            ("run", "Check, pin and score eligible ten-year comparisons"),
                            ("replay", "Verify an existing study packet from its original private library")):
        item = steps.add_parser(step, help=help_text)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT,
                          help="Private studio library containing pins and saved runs")
        if step == "check":
            item.add_argument("--maintenance-status", type=Path,
                              help="Require a recent matching maintenance record and show acquisition issues")
            item.add_argument("--wait-for-writer", action="store_true",
                              help="Retry a conflicting database lock for up to five one-minute intervals")
        if step == "replay":
            item.add_argument("--sha256", required=True, help="Study packet digest printed by run")
            item.add_argument("--render", action="store_true",
                              help="Regenerate only the named comparison HTML after successful replay")
        else:
            item.add_argument("--database", type=Path, default=world_trade_dates.DEFAULT_DATABASE)
            item.add_argument("--quality-snapshot", type=Path, default=world_trade_dates.DEFAULT_QUALITY)


def _changes(previous, row):
    if not previous or previous["request_sha256"] != row["request_sha256"]:
        return "First check for these settings"
    messages = []
    if previous["state"] != row["state"]:
        messages.append(previous["state"] + " → " + row["state"])
    if previous["window_sha256"] != row["window_sha256"]:
        messages.append("Window inputs changed")
    if (previous["warnings"], previous["blockers"]) != (row["warnings"], row["blockers"]):
        messages.append("Findings changed")
    if not messages and not row["window_sha256"]:
        return "Same blockers. No complete window."
    return " · ".join(messages) or "No change in window inputs or findings"


def _replace(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            _sync(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def _put(folder, data):
    key = digest(json_bytes(data))
    path = folder / (key + ".json")
    try:
        record(path, data)
    except FileExistsError:
        _get(folder, key)
    return key


def _get(folder, key):
    require(explore_variants._HASH.fullmatch(key), "Invalid packet ID")
    raw = explore_inputs._read(folder / (key + ".json"), 64 << 20)
    require(digest(raw) == key, "Study packet checksum mismatch")
    return json.loads(raw)


def _source_status(path, body):
    from quantlab import world_monitor

    status = json.loads(explore_inputs._read(path, 4 << 20))
    require(isinstance(status, dict) and status.get("verification_digest") == world_monitor._seal(status),
            "Invalid maintenance record")
    require(status["stage"] == "complete" and status["research_authorized"] is False
            and timedelta() <= now() - datetime.fromisoformat(status["finished"]) < timedelta(minutes=100),
            "Stale or incomplete archive maintenance")
    qa = status["batch_quality"]
    require(status["database"]["verified"] is True
            and status["database"]["projection_key"] == body["checkpoint"]["projection_key"]
            and qa["checkpoint"] == body["checkpoint"] and qa["state"] == body["database_state"]
            and qa["projection_lag_receipts"] == body["projection_lag_receipts"],
            "Maintenance and quality checkpoints differ")
    require(isinstance(status["issues"], list) and all(isinstance(x, str) for x in status["issues"])
            and isinstance(status["acquisition"]["state"], str) and isinstance(status["verification"], str),
            "Invalid maintenance details")
    return dict(finished=status["finished"], collection=status["acquisition"]["state"],
                verification=status["verification"], issues=status["issues"])


def _saved_packets(folder):
    latest = folder / "latest-run.json"
    if not latest.exists():
        return {}
    index = json.loads(explore_inputs._read(latest, 16 << 10))
    key = index["sha256"]
    packet = _get(folder, key)
    # The original pointer identified only the last batch. Preserve those
    # results and carry the last successful run of each study across partial runs.
    saved = {k: key for k in packet["results"]}
    if "by_study" in index:
        require(isinstance(index["by_study"], dict) and all(index["by_study"].get(k) == key for k in saved),
                "Inconsistent saved study index")
        saved.update(index["by_study"])
    return saved


def _refresh(root, folder, database, quality, *, monitor=False, maintenance=None):
    requests = plans()
    body = explore_readiness.assess(root, requests, database=database, quality=quality, shared=monitor)
    if monitor:
        body["temporary_export"] = True
    if (monitor and maintenance is None and database == world_trade_dates.DEFAULT_DATABASE
            and quality == world_trade_dates.DEFAULT_QUALITY):
        # A manual refresh of the installed library should retain the same
        # collection context. Standalone projections need no maintenance daemon.
        candidate = quality.with_name("status.json")
        if candidate.exists():
            maintenance = candidate
    if maintenance:
        body["maintenance"] = _source_status(maintenance, body)
    previous = {}
    history = folder / "last-check.json"
    if history.exists():
        saved = json.loads(explore_inputs._read(history, 64 << 20))
        require(saved["sha256"] == digest(json_bytes(saved["body"])), "Invalid previous readiness check")
        previous = saved["body"]["studies"]
    changes = {k: _changes(previous.get(k), v) for k, v in body["studies"].items()}
    for key, anchor in _saved_packets(folder).items():
        if key not in changes:
            continue
        packet = _get(folder, anchor)
        score = packet["results"][key]
        prior = _get(folder, packet["readiness_sha256"])
        difference = _changes(prior["studies"][key], body["studies"][key])
        if difference != "No change in window inputs or findings":
            changes[key] = f"Recheck saved run {score['id'][:10]} · {difference}"
    body.update(checked_utc=now().isoformat(), plans=requests, changes=changes, results={})
    return body


def _publish(folder, body):
    from quantlab.explore_report import render

    html = render(body).encode()
    _replace(folder / "last-check.json", json_bytes(dict(sha256=digest(json_bytes(body)), body=body)))
    _replace(folder / "readiness.html", html)


def _economic(value):
    # A zero-weight sleeve can change trailing zeroes (e.g. 0E-47 vs 0E-46).
    # Compare exact decimal values without rounding or changing the stored receipt.
    if isinstance(value, list):
        return [_economic(item) for item in value]
    if isinstance(value, dict):
        return {key: _economic(item) for key, item in value.items()}
    if isinstance(value, str):
        try:
            return Decimal(value).as_integer_ratio()
        except InvalidOperation:
            pass
    return value


def _result(report, request, row, checkpoint):
    require(report["state"] == "EXPLORATORY" and report["research_authorized"] is False
            and report["checkpoint"] == checkpoint and report["bundle_sha256"] == row["bundle_sha256"]
            and report["quality_sha256"] == row["quality_sha256"] and report["variant"] == request
            and len(report["common_sessions"]) == row["common_sessions"] == row["expected_sessions"],
            "Comparison differs from the screened dataset")
    benchmark = [{k: v for k, v in day.items() if k != "sleeves"}
                 for day in report["result"]["ledgers"]["benchmark"]]
    return dict(id=explore_variants.identifier(report), result_sha256=report["result_sha256"],
                benchmark_path_sha256=digest(json_bytes(_economic(benchmark))),
                summary=report["result"]["summary"], episodes=explore_attribution.explain(report))


def _eligible(body):
    return [k for k in body["plans"] if not k.endswith("-2025") and body["studies"][k]["state"] == "READY"]


def _matched(results):
    # Each scope can contain a different zero-weight sleeve, so the monetary path
    # and common metrics must agree even though the full ledger hashes differ.
    reference = None
    for result in results.values():
        summary = result["summary"]["benchmark"]
        basis = {k: v for k, v in summary.items() if k not in ("ledger_sha256", "closing_weights")}
        basis = _economic(basis)
        basis["path"] = result["benchmark_path_sha256"]
        require(reference is None or reference == basis, "The studies used different benchmark outcomes")
        reference = basis


def execute(root, folder, ready, provenance):
    require(not ready.get("temporary_export") and not ready["results"] and ready["plans"] == plans(), "Unexpected study plan")
    require(_provenance() == provenance, "Revision changed during readiness checks")
    # Store the entire screen before computing even the first portfolio return.
    screen = _put(folder, ready)
    results = {}
    for key in _eligible(ready):
        request, row = ready["plans"][key], ready["studies"][key]
        run = explore_variants.run(root, request, bundle=root / "pins" / row["bundle_sha256"],
                                   expected_checkpoint=ready["checkpoint"], expected_provenance=provenance)
        results[key] = _result(run, request, row, ready["checkpoint"])
    _matched(results)
    require(_provenance() == provenance, "Revision changed during the batch")
    packet = dict(schema=1, research_authorized=False, readiness_sha256=screen, results=results,
                  creator=provenance, finished_utc=now().isoformat())
    identifier = _put(folder, packet)
    return identifier, replay(root, folder, identifier)


def replay(root, folder, identifier):
    """Never consult the current database or replace a missing pin with newer evidence."""
    packet = _get(folder, identifier)
    body = _get(folder, packet["readiness_sha256"])
    require(type(packet["schema"]) is int and type(body["schema"]) is int
            and packet["schema"] == body["schema"] == 1 and packet["research_authorized"] is False
            and body["research_authorized"] is False and body["plans"] == plans() and not body["results"]
            and body["plans"].keys() == body["studies"].keys()
            and not body.get("temporary_export") and packet["results"]
            and set(packet["results"]) == set(_eligible(body)), "Unexpected studies or missing results")
    for key, request in body["plans"].items():
        row = body["studies"][key]
        require(row["research_authorized"] is False and row["quality_sha256"] == body["quality_sha256"]
                and row["request_sha256"] == digest(json_bytes(request)),
                "Study scope or quality changed")
        if not row["bundle_sha256"]:
            require(row["state"] == "BLOCKED" and row["blockers"], "Missing study pin")
            continue
        explore_readiness.replay(root, request, row, expected_checkpoint=body["checkpoint"])
        if key in packet["results"]:
            expected = packet["results"][key]
            receipt = explore_variants.reopen(root, expected["id"])
            require(receipt["database_state"] == body["database_state"]
                    and receipt["projection_lag_receipts"] == body["projection_lag_receipts"],
                    "Reported archive coverage differs from the pinned inputs")
            dataset = explore_inputs.load(root / "pins" / row["bundle_sha256"])
            explore_audit.audit_study(dataset, receipt, request)
            require(receipt["provenance"] == packet["creator"]
                    and json_bytes(_result(receipt, request, row, body["checkpoint"])) == json_bytes(expected),
                    "Comparison or attribution differs from replay")
    _matched(packet["results"])
    return dict(body, results=packet["results"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "studies", create=True)
    # A sleeping readiness job must not hold the research lock. Backups
    # inspect all .lock files, and other runs can publish between attempts.
    retries = 5 if args.step == "check" and args.wait_for_writer else 0
    while True:
        if not _attempt(root, folder, args, retries):
            return
        retries -= 1
        time.sleep(60)


def _attempt(root, folder, args, retries):
    """Return True only for a retryable lock collision."""
    from quantlab.explore_report import render

    with (folder / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.step == "replay":
            body = replay(root, folder, args.sha256)
            output = dict(state="REPLAY_VERIFIED", comparisons=len(body["results"]),
                          independent_accounts=2 * len(body["results"]), sha256=args.sha256, research_authorized=False)
            if args.render:
                path = folder / (args.sha256 + ".html")
                _replace(path, render(body).encode())
                output["results"] = str(path)
            print(json.dumps(output))
            return
        provenance = _provenance() if args.step == "run" else None
        try:
            # A scheduled check should never fill the permanent library with new raw copies.
            if args.step == "check":
                with TemporaryDirectory() as scratch:
                    body = _refresh(Path(scratch), folder, args.database, args.quality_snapshot,
                                    monitor=True, maintenance=args.maintenance_status)
            else:
                body = _refresh(root, folder, args.database, args.quality_snapshot)
            _publish(folder, body)
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError, duckdb.Error) as exc:
            if retries and isinstance(exc, duckdb.IOException) and "Conflicting lock is held" in str(exc):
                return True
            reason = "Check the archive and quality snapshot, then retry."
            if isinstance(exc, ValueError) and str(exc) in {
                "Stale or incomplete archive maintenance", "Maintenance and quality checkpoints differ",
                "Invalid maintenance record", "Invalid maintenance details",
            }:
                reason = f"{escape(str(exc))}. Review the latest archive maintenance job before retrying."
            elif isinstance(exc, duckdb.IOException) and "Conflicting lock is held" in str(exc):
                reason = "The archive writer was busy. Retry once maintenance finishes."
            notice = ("<!doctype html><meta charset=utf-8><title>Readiness unavailable</title>"
                      f"<h1>Readiness unavailable</h1><p>{reason} "
                      f"Refresh failed at {now().isoformat()}.</p>")
            _replace(folder / "readiness.html", notice.encode())
            raise
        output = dict(readiness=str(folder / "readiness.html"), responses=body["checkpoint"]["responses"],
                      studies={k: row["state"] for k, row in body["studies"].items()}, research_authorized=False)
        if "maintenance" in body:
            output["maintenance"] = body["maintenance"]
        if args.step == "run" and _eligible(body):
            key, scored = execute(root, folder, body, provenance)
            path = folder / (key + ".html")
            _replace(path, render(scored).encode())
            saved = _saved_packets(folder)
            saved.update(dict.fromkeys(scored["results"], key))
            _replace(folder / "latest-run.json", json_bytes(dict(sha256=key, by_study=saved)))
            for name in scored["results"]:
                body["changes"][name] = "Saved comparison verified on this checkpoint"
            _publish(folder, body)
            output.update(results=str(path), sha256=key, comparisons=len(scored["results"]),
                          independent_accounts=2 * len(scored["results"]))
        print(json.dumps(output))
        if args.step == "run" and not _eligible(body):
            raise SystemExit(2)
