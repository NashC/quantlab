"""Resumable historical ETF acquisition. Only the Pi holds the token and charges the ledger."""

import fcntl
import os
import re
import secrets
import subprocess
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, DecimalException
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _build
from quantlab.history_coverage import ARCHIVE_STARTS, STARTS, archive_symbols
from quantlab.history_events import _CASH_GAPS, _KNOWN_SPLITS, _check_action_window, _factor_drift
from quantlab.history_sources import _json, _read, normalize
from quantlab.history_validation import _series, validate_history
from quantlab.records import _sync, now, record

_PILOT = ("SPY", "IEF", "BIL")
_KINDS = ("eod", "div", "splits")
_SSH = ("/usr/bin/ssh", "-F", "/dev/null", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
        "-oUpdateHostKeys=no", "-oConnectTimeout=10", "-oClearAllForwardings=yes", "-oForwardAgent=no",
        "nash@pi5.local", "sudo", "-n", "/opt/quantlab-collector/run-history-request.sh")


def plan(start, through, symbols):
    selected = archive_symbols(symbols)
    if not (max(ARCHIVE_STARTS[s] for s in selected) <= start < through <= now().astimezone(NEW_YORK).date()
            and through >= max(STARTS.values())):
        raise ValueError("Use ordered dates inside the selected ETF histories and a supported capture cutoff")
    calendar = xnys(start, through)
    if not calendar.is_session(start) or not calendar.is_session(through) or calendar.session_close(through) > now():
        raise ValueError("Use two completed XNYS sessions")
    dates = [s.date().isoformat() for s in calendar.sessions_in_range(start, through)]
    schema = 3 if any(s not in STARTS for s in selected) else 2
    return dict(schema=schema, source="EODHD", first=dates[0], through=dates[-1], symbols=list(selected),
                close_utc=calendar.session_close(through).isoformat(),
                calendar="XNYS", calendar_version=version("exchange-calendars"), sessions_sha256=digest(json_bytes(dates)),
                sessions_per_symbol=len(dates), expected_price_rows=len(dates) * len(selected),
                planned_calls=len(selected) * len(_KINDS), endpoints=list(_KINDS))


def _budget_limit(policy, day):
    if policy is None:
        return 27 if day == "2026-12-13" else 18
    try:
        ceiling = 200
        if isinstance(policy, dict) and "policy_version" in policy:
            if type(policy["policy_version"]) is not int or policy["policy_version"] != 2:
                raise ValueError("Invalid Pi quota policy version")
            ceiling = 500
        if (isinstance(policy, dict)
                and set(policy) - {"max_batch", "policy_version"} == {"tier", "starts", "expires", "local_limit"}
                and type(policy.get("max_batch",1)) is int and 1 <= policy.get("max_batch",1) <= 400
                and policy["tier"] == "historian" and type(policy["local_limit"]) is int
                and 18 < policy["local_limit"] <= ceiling
                and all(str(date.fromisoformat(policy[k])) == policy[k] for k in ("starts", "expires"))
                and policy["starts"] <= day < policy["expires"]):
            return policy["local_limit"]
    except (ValueError, TypeError):
        pass
    raise ValueError("Invalid or expired Pi budget policy")


def _remote(request):
    try:
        reply = subprocess.run(_SSH, input=(request + "\n").encode("ascii"), capture_output=True,
                               check=True, timeout=270)
    except (subprocess.SubprocessError, OSError) as exc:
        if isinstance(exc, subprocess.CalledProcessError) and b"sudo: a password is required" in (exc.stderr or b""):
            raise ValueError("Renew Pi sudo in Terminal with ssh -t nash@pi5.local 'sudo -v', then retry") from None
        raise ValueError("Pi request failed. Check the helper, clock and quota before resuming") from None
    header, sep, body = reply.stdout.partition(b"\n")
    if not sep or len(header) > 1024 or len(body) > 2_000_000:
        raise ValueError("Invalid Pi response frame")
    info = _json(header)
    if not isinstance(info, dict):
        raise ValueError("Invalid Pi response header")
    if info.get("status") == "http" and type(info.get("code")) is int:
        raise ValueError(f"EODHD HTTP {info['code']}. Check the plan and quota before resuming")
    if info.get("status") == "budget" and not body:
        if (info.keys() - {"subscription"} != {"status", "remaining", "protected", "available", "utc_day", "next_allowed_at"}
                or not isinstance(info["next_allowed_at"], str)):
            raise ValueError("Invalid Pi budget response")
        remaining, protected, available = (info[k] for k in ("remaining", "protected", "available"))
        limit = _budget_limit(info.get("subscription"), info["utc_day"])
        if (not all(type(n) is int and 0 <= n <= limit for n in (remaining, protected, available))
                or protected > 18
                or available != max(0, remaining - protected)
                or info["utc_day"] != str(now().astimezone(UTC).date())
                or datetime.fromisoformat(info["next_allowed_at"]).utcoffset() != timedelta(0)):
            raise ValueError("Invalid or stale Pi budget. Check both clocks and the quota ledger")
        return {k: v for k, v in info.items() if k != "status"}, None
    if request == "budget" or info.get("status") != "ok":
        raise ValueError("Unexpected Pi reply")
    return info, body


def _backup_status(home, clock):
    """Check the installed backup job's last results, without running a backup or opening a vault."""
    if home != Path.home() / ".quantlab":
        raise ValueError("Use the backed-up archive at ~/.quantlab for preflight")
    base = Path.home() / "Library/Application Support/QuantLab/Backup"
    status = _json(_read(base / "status.json"))
    verified = {}
    for name in ("collector", "research"):
        job = status[name]
        checkpoint = _json(_read(base / f"{name}.json"))
        pending = base / f"{name}.pending"
        if (job.get("ok") is not True or job.get("pending") or job.get("overdue")
                or pending.exists() or pending.is_symlink()
                or not re.fullmatch("[0-9a-f]{64}", job["snapshot"])
                or not isinstance(checkpoint.get("verified_ids"), list)
                or job["snapshot"] not in checkpoint["verified_ids"]
                or any(job[key] != checkpoint[key] for key in ("snapshot", "restored", "checked_all"))):
            raise ValueError(f"Check {name} backup and restore status")
        checked = datetime.fromisoformat(job["checked"])
        for key, age in (("checked", timedelta(hours=3)), ("restored", timedelta(days=8)),
                         ("checked_all", timedelta(days=8))):
            when = datetime.fromisoformat(job[key])
            if when.utcoffset() != timedelta(0) or not timedelta(0) <= clock - when <= age or when > checked:
                raise ValueError(f"Check {name} backup timestamp for {key}")
        verified[name] = {key: job[key] for key in ("snapshot", "checked", "restored", "checked_all")}
    return verified


def preflight(home, batch, spec):
    """Check a fresh capture without creating a batch or sending a provider request."""
    folder = _batch_path(home, batch)
    path = home
    for name in ("", *folder.relative_to(home).parts):
        path = path / name
        if path.is_symlink() or path.exists() and (
                not path.is_dir() or path.stat().st_mode & 0o077 or not os.access(path, os.W_OK | os.X_OK)):
            raise ValueError("Expected private writable archive directories")
    if not home.is_dir() or folder.exists():
        raise ValueError("Use an existing private archive and an unused batch name. Verify existing batches separately")
    backups = _backup_status(home, now())
    budget, _ = _remote("budget")
    clock = now().astimezone(UTC)
    ready_at = datetime.fromisoformat(budget["next_allowed_at"])
    cutoff = datetime.combine(clock.date() + timedelta(days=1), datetime.min.time(), UTC) - timedelta(seconds=60)
    needs_paid = bool(set(spec["symbols"]) - STARTS.keys())
    ready = (budget["available"] > 0 and ready_at <= clock < cutoff and str(clock.date()) == budget["utc_day"]
             and (not needs_paid or bool(budget.get("subscription"))))
    return dict(status="READY_FOR_PROBE" if ready else "WAIT", batch=batch, plan=spec, backups=backups,
                budget=budget, enough_slots_for_plan=budget["available"] >= spec["planned_calls"],
                first_file=spec["symbols"][0] + "-eod.json", entitlement_checked=False, calls_this_run=0)


def _check(info, raw, request, previous):
    if (not isinstance(info, dict) or info.keys() != {"status", "request", "reserved", "received", "sha256"}
            or info["status"] != "ok"
            or info["request"] != request or digest(raw) != info["sha256"]):
        raise ValueError("Response identity or hash mismatch")
    reserved, received = (datetime.fromisoformat(info[k]) for k in ("reserved", "received"))
    if (any(t.utcoffset() != timedelta(0) for t in (reserved, received))
            or not previous < reserved <= received <= now() or reserved.date() != received.date()):
        raise ValueError("Invalid response chronology")
    return received


def _warnings(symbol, kind, panel, spec):
    first, last = spec["first"], spec["through"]
    if kind == "splits":
        ratios = {row["date"]: Decimal(row["ratio"]) for row in panel["splits"]}
        return [f"Check known split on {day}" for day, ratio in _KNOWN_SPLITS.get(symbol, {}).items()
                if first <= day <= last and ratios.get(day) != ratio]
    if kind == "div":
        days = [row["date"] for row in panel["dividends"]]
        issues = []
        if symbol in ("IEF", "TLT") and first <= "2007-09-04" <= last and "2007-09-04" not in days:
            issues.append("Check September 4, 2007 distribution")
        if not days and symbol != "GLD" and spec["sessions_per_symbol"] >= 252:
            issues.append("No distributions in a full year or longer")
        if symbol in _CASH_GAPS:
            gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days
                    for a, b in zip([first, *days], [*days, last])]
            if max(gaps) > _CASH_GAPS[symbol]:
                issues.append(f"Longest gap between distributions or window edges is {max(gaps)} days")
        return issues
    return []


def _consistency(panel, *, legacy=False):
    """Only assess adjacent returns once prices and both action endpoints are present."""
    bars = panel["bars"]
    flags = validate_history(bars, panel["dividends"], panel["splits"])["flags"]
    events = {row["date"] for kind in ("dividends", "splits") for row in panel[kind]}
    sessions = [row["date"] for row in bars]
    if not legacy:
        sessions.extend(f["date"] for f in flags if f["reason"] == "missing_session")
        sessions.sort()
    flags.extend(_factor_drift(bars, sessions, events))
    by_reason = defaultdict(set)
    for flag in flags:
        by_reason[flag["reason"]].add(flag["date"])
    return [f"{reason} on {min(days)}" if len(days) == 1 else
            f"{reason} on {len(days)} sessions, first {min(days)}" for reason, days in sorted(by_reason.items())]


def _validate(symbol, kind, group, spec, received, seen):
    """Replay each partial group through the import reader before spending the next call."""
    files = {name: pair[0] for name, pair in group.items()}
    receipt = dict(source="EODHD", status="collected", files={name: pair[1] for name, pair in group.items()})
    files["receipt.json"] = json_bytes(receipt)
    panels, _, _, _, evidence = normalize("EODHD", files, received)
    panel = panels[symbol]
    issues = []
    if kind == "eod":
        bars = panel["bars"]
        if symbol in STARTS or len(bars) == spec["sessions_per_symbol"]:
            _check_action_window(symbol, panel, receipt)
        else:
            # Archive-only receipts may document interior gaps. Require both
            # boundaries and validate every observed bar before buying actions.
            if not bars or bars[0]["date"] != spec["first"] or bars[-1]["date"] != spec["through"]:
                raise ValueError("Truncated historical price window")
            checks = validate_history(bars, [], [])
            if not checks["returns_checked"] or any(f["reason"] == "non_session" for f in checks["flags"]):
                raise ValueError("Invalid historical calendar")
            missing = [f["date"] for f in checks["flags"] if f["reason"] == "missing_session"]
            issues.append(f"Missing {len(missing)} interior sessions, first {missing[0]}")
        rows = _series(panel["bars"], "open", "high", "low", "close", "adjusted_close", "volume")
        identity = tuple((day, *values[:4], values[-1]) for day, values in rows)
        if identity in seen:
            raise ValueError("Repeated price and volume history across symbols")
        seen.add(identity)
    else:
        dates = {row["date"] for row in panel["bars"]}
        # Preserve archive-only events in verified XNYS gaps for review.
        # Never infer a tradable price or permit non-session actions.
        excluded = set(evidence[symbol].get("excluded_zero_volume", [])) if symbol not in STARTS else set()
        actions, field = ("dividends", "amount") if kind == "div" else ("splits", "ratio")
        for day, (value,) in _series(panel[actions], field):
            if kind == "splits" and value == 1:
                raise ValueError("Unusable action date or split")
            if day.isoformat() not in dates:
                if (symbol in STARTS or not spec["first"] < day.isoformat() < spec["through"]
                        or not xnys(date.fromisoformat(spec["first"]), date.fromisoformat(spec["through"])).is_session(day)):
                    raise ValueError("Unusable action date or split")
                reason = "excluded zero-volume date" if day.isoformat() in excluded else "missing price date"
                issues.append(f"Action on {reason} {day}")
    return issues + _warnings(symbol, kind, panel, spec), panel


def _write_part(path, frame):
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(frame)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)
    _sync(path.parent)


def _finish(folder, spec, files, metadata, warnings, completed, publish, capture_id):
    days = sorted({datetime.fromisoformat(m["received"]).astimezone(NEW_YORK).date().isoformat()
                   for m in metadata.values()})
    review = bool(warnings) or len(days) > 1
    receipt = dict(source="EODHD", capture_id=capture_id, status="review" if review else "collected", files=metadata,
                   completed=completed.isoformat(), flags=sorted(warnings), warnings=warnings,
                   plan=spec, retrieval_days=days)
    files["receipt.json"] = json_bytes(receipt)
    # Fail before publication if the historical importer would reject this delivery.
    manifest, _ = _build("EODHD", [files], date.fromisoformat(spec["through"]), completed)
    target = folder / "delivery"
    if publish and not target.exists() and not target.is_symlink():
        with TemporaryDirectory(dir=folder) as tmp:
            for name, data in files.items():
                with (Path(tmp) / name).open("xb") as stream:
                    os.fchmod(stream.fileno(), 0o600)
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            _sync(Path(tmp))
            os.rename(tmp, target)
        _sync(folder)
    if (target.is_symlink() or not target.is_dir() or {p.name for p in target.iterdir()} != files.keys()
            or any(_read(target / name) != data for name, data in files.items())):
        raise ValueError("Historical delivery differs from the saved responses")
    return dict(status=receipt["status"].upper(), delivery=str(target),
                receipt_sha256=digest(files["receipt.json"]), retrieval_days=days,
                warnings=warnings, normalized_sha256=manifest["normalized_sha256"])


def _batch(folder, spec, capture_id, max_calls, probe, home):
    publish = max_calls is not None
    files, metadata, warnings, seen = {}, {}, {}, set()
    corrected = {}
    previous = datetime.fromisoformat(spec["close_utc"])
    predecessor = "-"
    calls = recovered = 0
    delivery = folder / "delivery"
    finished = delivery.exists() or delivery.is_symlink()
    order = [f"{s}-{k}.json.part" for s in spec["symbols"] for k in _KINDS]
    present = {p.name for p in folder.iterdir() if p.name.endswith(".part")}
    if present != set(order[:len(present)]) or finished and len(present) != len(order):
        raise ValueError("Missing or unexpected response checkpoint")
    if finished or not publish or (probe and present):
        max_calls = 0

    def progress():
        prices = {name: {k: meta[k] for k in ("first", "through", "rows", "sha256")}
                  for name, meta in metadata.items() if name.endswith("-eod.json")}
        return dict(plan=spec, verified_prices=prices, completed_calls=len(metadata),
                    remaining_endpoints=len(order) - len(metadata),
                    calls_this_run=calls, recovered_responses=recovered, research_authorized=False)

    for symbol in spec["symbols"]:
        group = {}
        for kind in _KINDS:
            name = f"{symbol}-{kind}.json"
            request = f"{capture_id} {predecessor} {symbol} {kind} {spec['first']} {spec['through']}"
            part = folder / (name + ".part")
            saved = part.name in present
            if saved:
                frame = _read(part)
                header, _, raw = frame.partition(b"\n")
                info = _json(header)
            else:
                if calls + recovered >= max_calls:
                    return dict(progress(), status="INCOMPLETE", next_file=name, budget=None, warnings=warnings)
                # A resumed batch may be much older than its initial preflight.
                # Keep local replay available during a backup outage.
                if not (calls or recovered) and home == Path.home() / ".quantlab":
                    _backup_status(home, now())
                info, raw = _remote(request)
                if raw is None:
                    return dict(progress(), status="INCOMPLETE", next_file=name, budget=info, warnings=warnings)
                if info.pop("replayed", False) is True:
                    recovered += 1
                else:
                    calls += 1
            previous = _check(info, raw, request, previous)
            canonical = json_bytes(info) + raw
            if saved and frame != canonical:
                raise ValueError("Invalid response checkpoint")
            predecessor = digest(canonical)
            if not saved:
                _write_part(part, canonical)
            try:
                rows = _json(raw)
                if not isinstance(rows, list):
                    raise ValueError("Expected an array")
                meta = dict(first=spec["first"], through=spec["through"], rows=len(rows),
                            sha256=info["sha256"], reserved=info["reserved"], received=info["received"],
                            checkpoint_sha256=predecessor)
                group[name] = raw, meta
                issues, panel = _validate(symbol, kind, group, spec, previous, seen)
                consistency = []
                if kind == "splits":
                    legacy = spec["schema"] == 2 and len(panel["bars"]) < spec["sessions_per_symbol"]
                    consistency = _consistency(panel, legacy=legacy)
                    if legacy:
                        corrected[f"{symbol}-eod.json"] = _consistency(panel)
            except (ValueError, DecimalException, KeyError, TypeError, OverflowError, RecursionError):
                raise ValueError(f"Rejected {name}. Check response format, session coverage and entitlement. "
                                 "Checkpoint retained for review") from None
            if issues:
                warnings[name] = issues
            if consistency:
                warnings[f"{symbol}-eod.json"] = consistency
            files[name], metadata[name] = raw, meta
    if not finished and not publish:
        return dict(progress(), status="INCOMPLETE", next_file="receipt.json", warnings=warnings)
    details = _finish(folder, spec, files, metadata, warnings, previous, publish, capture_id)
    # The original receipt bytes are part of its identity. Reproduce them first,
    # then expose today's diagnostics without modifying the sealed delivery.
    if corrected and (warnings | corrected) != warnings:
        details.update(receipt_warnings=warnings, warnings=warnings | corrected)
    return dict(progress(), **details)


def _batch_path(home, batch):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", batch):
        raise ValueError("Use a short batch name with letters, numbers, dashes or underscores")
    return home / "providers" / "eodhd" / "historical" / batch


def process(home, batch, spec=None, max_calls=None, *, probe=False):
    """Omit both spec and max_calls for an entirely offline, read-only replay."""
    target = _batch_path(home, batch)
    publish = spec is not None
    if probe and max_calls != 1:
        raise ValueError("A price probe is limited to one endpoint")
    if publish and (type(max_calls) is not int or not 1 <= max_calls <= 30):
        raise ValueError("Set --max-calls between 1 and 30")
    if not publish and max_calls is not None:
        raise ValueError("Cannot spend calls during verification")
    if publish and home == Path.home() / ".quantlab" and not target.exists():
        # A failed backup check must not leave an empty batch at a fresh name.
        _backup_status(home, now())
    folder = home
    for name in ("", *target.relative_to(home).parts):
        folder = folder / name
        if publish:
            folder.mkdir(mode=0o700, parents=folder == home, exist_ok=True)
        if folder.is_symlink() or not folder.is_dir() or (publish and folder.stat().st_mode & 0o077):
            raise ValueError("Expected a private batch directory")
    lock = folder / ".lock"
    if lock.is_symlink():
        raise ValueError("Unexpected lock link")
    with lock.open("a" if publish else "rb") as locked:
        fcntl.flock(locked, fcntl.LOCK_EX if publish else fcntl.LOCK_SH)
        path = folder / "plan.json"
        if publish and not path.exists():
            if any(p.name != ".lock" for p in folder.iterdir()):
                raise ValueError("Missing original plan")
            record(path, dict(plan=spec, capture_id=secrets.token_hex(16)))
        saved = _read(path)
        state = _json(saved)
        original, capture_id = state["plan"], state["capture_id"]
        if not re.fullmatch("[0-9a-f]{32}", capture_id):
            raise ValueError("Invalid batch identity")
        expected = plan(date.fromisoformat(original["first"]), date.fromisoformat(original["through"]), original["symbols"])
        current = expected
        if original.get("schema") == 2:
            expected = dict(expected, schema=2)
        if saved != json_bytes(dict(plan=expected, capture_id=capture_id)) or publish and spec not in (expected, current):
            raise ValueError("Batch plan changed. Use a fresh batch name")
        return _batch(folder, expected, capture_id, max_calls, probe, home)


def arguments(commands):
    from quantlab import eodhd_queue

    modes = commands.add_parser("eodhd-history", help="Plan, download or replay historical ETF receipts")
    actions = modes.add_subparsers(dest="operation", required=True)
    eodhd_queue.arguments(actions)
    actions.add_parser("budget", help="Read the shared Pi budget without contacting the provider")
    actions.add_parser("verify", help="Replay saved responses offline").add_argument("batch")
    for name, help_text in (("plan", "Count sessions and requests offline"),
                            ("preflight", "Check backup status and Pi budget for a new batch without spending"),
                            ("probe", "Fetch only the first price history, reusing any saved response"),
                            ("download", "Fetch or resume the full plan up to the specified call limit")):
        parser = actions.add_parser(name, allow_abbrev=False, help=help_text)
        parser.add_argument("--start", type=date.fromisoformat, default=max(STARTS.values()))
        parser.add_argument("--through", type=date.fromisoformat, required=True)
        parser.add_argument("--symbols", nargs="+", choices=sorted(ARCHIVE_STARTS), default=_PILOT)
        if name != "plan":
            parser.add_argument("batch", help="Private batch name, reused to resume")
        if name == "download":
            parser.add_argument("--max-calls", type=int, required=True, help="Hard limit for this invocation")


def run(args, home):
    if args.operation == "queue":
        from quantlab import eodhd_queue

        report = eodhd_queue.run(args, home)
    elif args.operation == "budget":
        report, _ = _remote("budget")
    elif args.operation == "verify":
        report = process(home, args.batch)
    else:
        report = plan(args.start, args.through, args.symbols)
        if args.operation == "preflight":
            report = preflight(home, args.batch, report)
        elif args.operation == "probe":
            report = process(home, args.batch, report, 1, probe=True)
            if report["status"] == "INCOMPLETE" and report["completed_calls"] == 1:
                report["status"] = "REVIEW" if report["warnings"] else "PRICE_VERIFIED"
        elif args.operation == "download":
            report = process(home, args.batch, report, args.max_calls)
    print(json_bytes(report).decode(), end="")
    if report.get("status") in ("INCOMPLETE", "REVIEW", "WAIT"):
        raise SystemExit(2)
