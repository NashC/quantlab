"""Offline discovery and preparation of one owner-reviewed Marilux price delivery."""

import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _build as _snapshot, _directory
from quantlab.history_coverage import STARTS, panel_symbols
from quantlab.history_inventory import _build
from quantlab.history_qualification import _block_repeated_series, _price_flags
from quantlab.history_sources import _json, _label, _members, _read
from quantlab.ingest import EXPORT_SETTINGS, _export_rows, _retrieval_time
from quantlab.records import _sync, now, record


def plan(symbols, start, through):
    """Predict the exact coverage of one requested pair before spending a download."""
    selected = panel_symbols(symbols)
    if (len(selected) > 5 or not date(2003, 9, 10) <= start <= through
            or through < max(STARTS.values()) or through.year > 2100):
        raise ValueError("Plan one group of up to five funds within the supported daily export window")
    calendar = xnys(start, through)
    if not calendar.is_session(through):
        raise ValueError("Plan a trading session for the cutoff")
    expected = {}
    for symbol in selected:
        days = calendar.sessions_in_range(max(start, STARTS[symbol]), through)
        expected[symbol] = dict(first=days[0].date().isoformat(), last=through.isoformat(), paired=len(days))
    return dict(schema=1, purpose="planned_price_pair", symbols=list(selected),
                start=start.isoformat(), through=through.isoformat(), expected=expected,
                close_utc=calendar.session_close(through).isoformat(),
                next_open_utc=calendar.session_open(calendar.next_session(through)).isoformat(),
                settings=EXPORT_SETTINGS.copy(), research_authorized=False)


def _check_plan(requested, draft):
    if not isinstance(requested, dict):
        raise ValueError("Expected a price acquisition plan")
    expected = plan(draft["symbols"], date.fromisoformat(requested["start"]), date.fromisoformat(draft["through"]))
    if json_bytes(requested) != json_bytes(expected):
        raise ValueError("Plan differs from the selected symbols, cutoff or expected coverage")
    if [(p["symbols"], p["start"]) for p in draft["pairs"]] != [(expected["symbols"], expected["start"])]:
        raise ValueError("Expected one matched ZIP pair for the planned group and start date")
    for symbol, fields in expected["expected"].items():
        observed = draft["coverage"].get(symbol, {})
        if any(observed.get(k) != value for k, value in fields.items()):
            raise ValueError(f"{symbol} coverage differs from the acquisition plan")
    return digest(json_bytes(expected))


def _chrome_times(history, downloads, files, through):
    """Read only matching completed download records. Never retain URLs or profile paths."""
    if history.is_symlink() or not history.is_file():
        raise ValueError("Expected a regular Chrome History database")
    times = {}
    calendar = xnys(through, through)
    close = calendar.session_close(through)
    next_open = calendar.session_open(calendar.next_session(through))
    try:
        with closing(sqlite3.connect(history.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            for name, data in files.items():
                path = str(downloads.resolve() / name)
                rows = db.execute("""
                    SELECT id, start_time, end_time, received_bytes, total_bytes, hash
                    FROM downloads WHERE target_path = ? AND current_path = ? AND state = 1 LIMIT 2
                """, (path, path)).fetchall()
                if len(rows) != 1:
                    raise ValueError(f"Need one unambiguous completed download for {name}")
                key, start, end, size, total, sha = rows[0]
                if (size != len(data) or total not in (0, -1, size)
                        or sha not in (b"", "", bytes.fromhex(digest(data)))
                        or type(start) is not int or type(end) is not int or not 0 < start <= end):
                    raise ValueError(f"Chrome download metadata mismatch for {name}")
                urls = db.execute("""
                    SELECT chain_index, url FROM downloads_url_chains WHERE id = ? ORDER BY chain_index LIMIT 21
                """, (key,)).fetchall()
                if not 1 <= len(urls) <= 20:
                    raise ValueError(f"Missing or excessive download redirects for {name}")
                for index, (position, url) in enumerate(urls):
                    source = urlsplit(url.removeprefix("blob:"))
                    if (index != position or source.scheme != "https"
                            or source.netloc not in ("marilux.dev", "www.marilux.dev")):
                        raise ValueError(f"Unconfirmed Marilux origin for {name}")
                epoch = datetime(1601, 1, 1, tzinfo=UTC)
                started = epoch + timedelta(microseconds=start)
                finished = epoch + timedelta(microseconds=end)
                if not close <= started <= finished < next_open or finished > now():
                    raise ValueError(f"Chrome transfer outside the completed session window for {name}")
                times[name] = finished.isoformat()
    except (sqlite3.Error, OverflowError, AttributeError) as error:
        raise ValueError("Cannot verify Chrome download records") from error
    return times


def _downloads(folder, selected, through):
    files = {}
    for path in sorted(_directory(folder).iterdir()):
        label = re.fullmatch(r"([A-Za-z_]+)_day_(raw|adj)_\d{4}-\d\d-\d\d_(\d{4}-\d\d-\d\d)"
                             r"( \(\d+\))?\.zip", path.name)
        if not label or label[3] != through.isoformat():
            continue
        names = label[1].split("_")
        if not set(names).intersection(selected):
            continue
        if label[4]:
            raise ValueError("Isolate one retrieval with original filenames before scanning duplicate downloads")
        if len(files) >= 2 * len(selected) or sum(map(len, files.values())) + path.lstat().st_size > 64 * 1024**2:
            raise ValueError("Expected at most one price pair per fund and 64 MiB of downloads")
        files[path.name] = _read(path)
    return files


def scan(folder, symbols, through, chrome_history=None, *, plan_path=None):
    """Generate a receipt draft. Only exact canonical names for this cutoff enter consideration."""
    selected = panel_symbols(symbols)
    files = _downloads(folder, selected, through)
    times = _chrome_times(chrome_history, folder, files, through) if chrome_history else {}
    draft = _inspect(files, selected, through, times, "chrome" if chrome_history else "owner")
    if plan_path is not None and not draft["issues"]:
        draft["plan_sha256"] = _check_plan(_json(_read(plan_path)), draft)
    return draft, files


def _inspect(files, selected, through, times, source):
    """Rebuild the coverage from original ZIP bytes, including during planned import."""
    manifest, _, prices = _build(files, through, now())
    # Reverse the stage parser's unique (symbol, mode) membership to find original pairs.
    groups = {}
    for name, data in files.items():
        mode = "raw" if "_day_raw_" in name else "adj"
        tickers = []
        for member, csv in _members(name, data):
            _, rows = _export_rows(member, csv, per_symbol=True, symbols=STARTS)
            tickers.append(next(rows)[2])  # _build verified every row and one ticker per member.
        members = tuple(sorted(tickers))
        if set(members) - set(selected):
            raise ValueError("A group contains additional ETFs. Include the full group or isolate the delivery")
        start = _label(name, mode)[2].isoformat()
        groups.setdefault((members, start), {})[mode] = name

    issues, pairs, coverage = [], [], {}
    for (members, start), group in sorted(groups.items()):
        if len(group) != 2:
            issues.append(f"Match raw and adjusted ZIPs for {', '.join(members)} starting {start}")
        elif files[group["raw"]] == files[group["adj"]]:
            issues.append(f"Identical ZIP contents for {', '.join(members)}")
        else:
            pairs.append(dict(symbols=list(members), start=start, **group))
    raw, adj = prices["raw"], prices["adj"]
    starts = {symbol: max(STARTS[symbol], date.fromisoformat(pair["start"]))
              for pair in pairs for symbol in pair["symbols"]}
    calendar = xnys(min(STARTS.values()), through)
    histories = {}
    for symbol in selected:
        fund = manifest["funds"][symbol]
        if not fund["raw"] and not fund["adj"]:
            issues.append(f"Missing both exports for {symbol}")
            continue
        days = sorted(d for s, d in raw if s == symbol)
        if not days or days != sorted(d for s, d in adj if s == symbol):
            issues.append(f"Unmatched sessions for {symbol}")
            continue
        if any(fund[mode]["invalid_bars"] for mode in ("raw", "adj")) or fund["raw"]["unexpected_rows"]:
            issues.append(f"Invalid bars or unexpected sessions for {symbol}")
            continue
        coverage[symbol] = dict(first=days[0], last=days[-1], paired=len(days),
                                missing_since_fund_start=fund["raw"]["missing_sessions"])
        if symbol in starts:
            expected = calendar.date_to_session(starts[symbol], direction="next").date().isoformat()
            if days[0] != expected:
                issues.append(f"{symbol} missing requested opening session {expected}")
        shared_gaps = [g for g in fund["raw"]["gaps"] if g["kind"] == "internal"]
        if shared_gaps:
            gap = shared_gaps[0]
            issues.append(f"{symbol} missing paired sessions from {gap['first']} through {gap['last']}")
        if days[-1] != through.isoformat():
            issues.append(f"Missing terminal session for {symbol}")
        bars = [dict(date=day, **raw[symbol, day], adjusted_close=adj[symbol, day]["close"]) for day in days]
        histories[symbol] = bars
        flags = _price_flags(symbol, bars, adj, through.isoformat())
        if flags:
            issues.append(f"{symbol} {flags[0]['reason']} on {flags[0]['date']}")
    checks = {symbol: {"blockers": []} for symbol in histories}
    _block_repeated_series(histories, checks)
    issues.extend(sorted({reason for check in checks.values() for reason in check["blockers"]}))
    return dict(schema=1, purpose="price_acquisition_only", through=through.isoformat(),
                symbols=list(selected), pairs=pairs, coverage=coverage, issues=issues,
                files={name: dict(sha256=sha, retrieved_at_utc=times.get(name))
                       for name, sha in manifest["files"].items()},
                time_source=source,
                source_url="https://marilux.dev/en/data", terms_reviewed_on=None,
                settings=EXPORT_SETTINGS.copy(), confirmed_originals_times_and_settings=False)


def _timestamps(receipt, observed):
    if not isinstance(receipt.get("files"), dict) or not all(
            isinstance(item, dict) for item in receipt["files"].values()):
        raise ValueError("Expected a reviewed acquisition file list")
    if receipt["issues"]:
        raise ValueError("Resolve delivery issues before preparation. " + " · ".join(receipt["issues"]))
    if receipt.get("confirmed_originals_times_and_settings") is not True:
        raise ValueError("Confirm the originals, retrieval times and all export settings")
    reviewed = receipt["terms_reviewed_on"]
    if (not isinstance(reviewed, str) or date.fromisoformat(reviewed).isoformat() != reviewed
            or date.fromisoformat(reviewed) > observed.astimezone(NEW_YORK).date()):
        raise ValueError("Supply the actual terms review date")
    through = date.fromisoformat(receipt["through"])
    calendar = xnys(through, through)
    close = calendar.session_close(through)
    next_open = calendar.session_open(calendar.next_session(through))
    days, stamps = set(), {}
    for name, entry in receipt["files"].items():
        value = entry["retrieved_at_utc"]
        if not isinstance(value, str):
            raise ValueError(f"Actual UTC retrieval timestamp required for {name}")
        stamp = _retrieval_time(dict(retrieved_at_utc=datetime.fromisoformat(value)), observed)
        if not close <= stamp < next_open:
            raise ValueError("Retrieve each export after the cutoff close and before the next open")
        stamps[name] = stamp
        days.add(stamp.astimezone(NEW_YORK).date())
    if len(days) != 1:
        raise ValueError("Use one New York retrieval day for all files")
    return stamps


def _validate(draft, receipt):
    stamps = _timestamps(receipt, now())
    draft.update(confirmed_originals_times_and_settings=True, terms_reviewed_on=receipt["terms_reviewed_on"])
    if draft["time_source"] == "owner":
        for name, entry in draft["files"].items():
            entry["retrieved_at_utc"] = receipt["files"][name]["retrieved_at_utc"]
    if json_bytes(draft) != json_bytes(receipt):
        raise ValueError("Receipt differs from verified files, retrieval records or required settings")
    return stamps


def _bundle(pair, files, receipt, stamps):
    raw, adj = pair["raw"], pair["adj"]
    terms = "https://marilux.dev/en/terms reviewed " + receipt["terms_reviewed_on"]
    config = dict(raw_file=raw, adjusted_file=adj, source_url=receipt["source_url"], terms_reference=terms,
                  time_source=receipt["time_source"], acquisition_sha256=digest(json_bytes(receipt)))
    lines = [f"{key} = {json.dumps(value)}" for key, value in config.items()]
    for role, name in (("raw", raw), ("adjusted", adj)):
        lines.append(f"{role}_retrieved_at_utc = {stamps[name].isoformat()}")
    lines.append(f"retrieved_at_utc = {max(stamps[raw], stamps[adj]).isoformat()}")
    lines.append("[settings]")
    lines.extend(f"{key} = {json.dumps(value)}" for key, value in EXPORT_SETTINGS.items())
    return {"bundle.toml": ("\n".join(lines) + "\n").encode(), raw: files[raw], adj: files[adj]}


def verify_prepared(files, through, observed):
    """Recheck the exact completed preparation at import and from archived bytes at replay."""
    raw = files["acquisition.json"]
    receipt = _json(raw)
    if (not isinstance(receipt, dict) or type(receipt.get("schema")) is not int or receipt["schema"] != 1
            or receipt.get("purpose") != "price_acquisition_only" or receipt["through"] != through.isoformat()
            or receipt["settings"] != EXPORT_SETTINGS or receipt["time_source"] not in ("chrome", "owner")
            or raw != json_bytes(receipt)):
        raise ValueError("Invalid acquisition receipt or mismatched cutoff")
    stamps = _timestamps(receipt, observed)
    candidates = [pair for pair in receipt["pairs"] if pair["raw"] in files and pair["adj"] in files]
    if len(candidates) != 1:
        raise ValueError("Expected a single reviewed acquisition pair")
    pair = candidates[0]
    for name in (pair["raw"], pair["adj"]):
        if digest(files[name]) != receipt["files"][name]["sha256"]:
            raise ValueError("Prepared ZIP differs from the reviewed acquisition")
    if "plan_sha256" in receipt:
        originals = {name: files[name] for name in (pair["raw"], pair["adj"])}
        selected = panel_symbols(receipt["symbols"])
        times = {name: entry["retrieved_at_utc"] for name, entry in receipt["files"].items()}
        rebuilt = _inspect(originals, selected, through, times, receipt["time_source"])
        expected = plan(selected, date.fromisoformat(pair["start"]), through)
        rebuilt.update(plan_sha256=_check_plan(expected, rebuilt),
                       confirmed_originals_times_and_settings=True, terms_reviewed_on=receipt["terms_reviewed_on"])
        if json_bytes(rebuilt) != raw:
            raise ValueError("Planned acquisition differs from its ZIPs or calendar")
    if files["bundle.toml"] != _bundle(pair, files, receipt, stamps)["bundle.toml"]:
        raise ValueError("Prepared bundle differs from the reviewed acquisition")


def prepare(folder, receipt_path, out, home, chrome_history=None, *, plan_path=None):
    receipt = _json(_read(receipt_path))
    draft, files = scan(folder, receipt["symbols"], date.fromisoformat(receipt["through"]), chrome_history)
    if "plan_sha256" in receipt and plan_path is None:
        raise ValueError("Supply the original --plan for this reviewed acquisition")
    if plan_path is not None:
        identity = _check_plan(_json(_read(plan_path)), draft)
        if "plan_sha256" in receipt:
            draft["plan_sha256"] = identity
    stamps = _validate(draft, receipt)
    if plan_path is not None:
        # Also bind legacy unplanned drafts when the operator requests a plan at preparation.
        draft["plan_sha256"] = identity
    groups = {"_".join(pair["symbols"]): _bundle(pair, files, draft, stamps) for pair in draft["pairs"]}
    checked = [group | {"acquisition.json": json_bytes(draft)} for group in groups.values()]
    _snapshot("Marilux", checked, date.fromisoformat(draft["through"]), now())

    parent = out.parent.resolve(strict=True)
    if (not out.name or out.name == ".." or parent.is_relative_to(home)
            or any((p / ".git").exists() for p in (parent, *parent.parents))):
        raise ValueError("Choose a new private directory outside the archive and Git checkouts")
    target = parent / out.name
    target.mkdir(mode=0o700)
    for name, contents in {"delivery": files, **groups}.items():
        directory = target / name
        directory.mkdir(mode=0o700)
        for filename, data in contents.items():
            with os.fdopen(os.open(directory / filename, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        _sync(directory)
    # The final receipt marks a complete preparation. Never reuse an interrupted directory.
    record(target / "acquisition.json", draft)
    _sync(parent)
    return dict(prepared=target.as_uri(), acquisition_sha256=digest(json_bytes(draft)),
                through=draft["through"], stage="delivery", bundles=sorted(groups), research_authorized=False)


def arguments(commands):
    actions = commands.add_parser("history-acquire", help="Prepare reviewed historical price downloads").add_subparsers(
        dest="operation", required=True)
    audit = actions.add_parser("inventory", help="Check EODHD and Marilux coverage before requesting any files")
    provenance = actions.add_parser("provenance", help="Check original paired export receipts without importing")
    provenance.add_argument("snapshot")
    provenance.add_argument("--downloads", type=Path, help="Check original files against a Chrome transfer record")
    provenance.add_argument("--chrome-history", type=Path, help="Opt in to matching local Chrome download records")
    for cmd in (audit, provenance):
        cmd.add_argument("--start", required=True, type=date.fromisoformat)
        cmd.add_argument("--through", required=True, type=date.fromisoformat)
        cmd.add_argument("--symbols", nargs="+", required=cmd is provenance, choices=sorted(STARTS))
    close = actions.add_parser("close-request", help="Retire a completed or abandoned verification request")
    close.add_argument("id")
    check = actions.add_parser("check-request", help="Recheck a saved plan against current archive coverage")
    check.add_argument("id")
    check.add_argument("--plan", required=True, type=Path)
    request = actions.add_parser("plan", help="Check for repeats before planning a targeted verification pair")
    request.add_argument("--verification-reason", help="Reserve an uncovered comparison for this specific question")
    request.add_argument("--replace-unreceipted", type=Path, metavar="AUDIT",
                         help="After exhausting transfer evidence, name the saved provenance report")
    request.add_argument("--start", required=True, type=date.fromisoformat)
    inspect = actions.add_parser("scan", help="Identify matched daily ZIPs and print a JSON review template")
    for cmd in (request, inspect):
        cmd.add_argument("--symbols", required=True, nargs="+", choices=sorted(STARTS))
        cmd.add_argument("--through", required=True, type=date.fromisoformat)
    write = actions.add_parser("prepare", help="Check a reviewed receipt and write private copies")
    write.add_argument("--receipt", required=True, type=Path)
    write.add_argument("--out", required=True, type=Path)
    for cmd in (inspect, write):
        cmd.add_argument("--plan", type=Path, help="Require a single pair matching this saved plan")
        cmd.add_argument("--downloads", required=True, type=Path)
        cmd.add_argument("--chrome-history", type=Path, help="Opt in to matching local Chrome download records")


def run(args, home):
    from quantlab import acquisition_inventory

    if args.operation == "inventory":
        print(json_bytes(acquisition_inventory.inventory(home, args.symbols, args.start, args.through)).decode(), end="")
    elif args.operation == "provenance":
        report = acquisition_inventory.provenance(home, args.snapshot, args.symbols, args.start, args.through,
                                                  downloads=args.downloads, chrome_history=args.chrome_history)
        print(json_bytes(report).decode(), end="")
        if report["blockers"]:
            raise SystemExit(2)
    elif args.operation == "close-request":
        print(json_bytes(acquisition_inventory.close_request(home, args.id)).decode(), end="")
    elif args.operation == "check-request":
        result = acquisition_inventory.check_request(home, args.id, _json(_read(args.plan)))
        print(json_bytes(result).decode(), end="")
        if result["status"] == "BLOCKED":
            raise SystemExit(2)
    elif args.operation == "plan":
        requested = plan(args.symbols, args.start, args.through)
        if args.replace_unreceipted and (home is None or not args.verification_reason):
            raise ValueError("Set QL_HOME and give a --verification-reason for a replacement")
        if home is None:
            requested.update(purpose="calendar_preview", download_authorized=False)
            print("Calendar preview only. Set QL_HOME to check the archive before any request.", file=sys.stderr)
        else:
            if args.verification_reason:
                replacement = _json(_read(args.replace_unreceipted)) if args.replace_unreceipted else None
                if args.replace_unreceipted and not isinstance(replacement, dict):
                    raise ValueError("Supply the complete saved provenance report")
                key, report = acquisition_inventory.reserve(home, requested, args.verification_reason,
                                                            replace_unreceipted=replacement)
            else:
                key = None
                report = acquisition_inventory.inventory(home, args.symbols, args.start, args.through)
            if not key:
                print(json_bytes(report).decode(), end="")
                print("No request created. Review coverage, open requests and the verification reason. "
                      "Replacements require an eligible audit and the current transfer window.", file=sys.stderr)
                raise SystemExit(2)
            print(f"Verification request {key}", file=sys.stderr)
        print(json.dumps(requested, indent=2, sort_keys=True))
    elif args.operation == "scan":
        draft, _ = scan(args.downloads, args.symbols, args.through, args.chrome_history, plan_path=args.plan)
        print(json.dumps(draft, indent=2, sort_keys=True))
        if draft["issues"]:
            raise SystemExit(2)
    else:
        print(json_bytes(prepare(args.downloads, args.receipt, args.out, home, args.chrome_history,
                                 plan_path=args.plan)).decode(), end="")
