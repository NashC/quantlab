"""Private, content-addressed history captures. No strategy or portfolio entry point."""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path
from tempfile import NamedTemporaryFile

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history_coverage import ARCHIVE_STARTS, STARTS, archive_overlap, coverage, panel_coverage
from quantlab.history_sources import normalize, read_sources
from quantlab.history_validation import validate_history
from quantlab.records import _sync, now, record


def _directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a regular history directory")
    return path


def _blob(directory, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("Expected a full SHA-256 history ID")
    path = _directory(directory) / key
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing history object or unexpected link")
    data = path.read_bytes()
    if digest(data) != key:
        raise ValueError(f"History hash mismatch for {key}")
    return data


def _put(directory, data):
    key = digest(data)
    path = directory / key
    if not path.exists() and not path.is_symlink():
        with NamedTemporaryFile(dir=directory) as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
    if _blob(directory, key) != data:
        raise ValueError("History content collision")
    return key


def _diagnostics(panel, checks):
    """Explain flagged cash dates without inferring a payment or editing any value."""
    if panel["actions"] == "missing":
        return {}
    flags = {}
    for flag in checks["flags"]:
        flags.setdefault(flag["date"], set()).add(flag["reason"])
    cash = {row["date"] for row in panel["dividends"]}
    splits = {row["date"] for row in panel["splits"]}
    result = {}
    sessions = (bar for bar in panel["bars"] if "non_session" not in flags.get(bar["date"], ()))
    for previous, bar in pairwise(sessions):
        day = bar["date"]
        reasons = flags.get(day, set())
        if day not in cash or day in splits or "return_gap" not in reasons:
            continue
        if "factor_gap" not in reasons and "nonpositive_factor" not in reasons:
            result[day] = "consistent_with_backward_adjustment"
        elif "factor_gap" in reasons:
            # Compare adjusted growth with price-only growth, using exact fractions.
            adjusted = Fraction(bar["adjusted_close"]) / Fraction(previous["adjusted_close"])
            raw = Fraction(bar["close"]) / Fraction(previous["close"])
            if abs(adjusted - raw) * 10000 <= checks["tolerance_bp"]:
                result[day] = "consistent_with_price_only"
    return result


def _build(provider, groups, through, observed, *, schema=None):
    if schema is not None and (type(schema) is not int or schema not in (1, 2, 3)):
        raise ValueError("Unknown historical snapshot format")
    if observed.tzinfo is None or observed > now():
        raise ValueError("Invalid capture time")
    if not max(STARTS.values()) <= through <= observed.astimezone(NEW_YORK).date():
        raise ValueError("Use a cutoff between the latest fund start and today")
    calendar = xnys(date(1993, 1, 1), through)
    if not calendar.is_session(through) or calendar.session_close(through) > observed:
        raise ValueError("Use a completed XNYS session for --through")
    panels, sources, issues, evidence = {}, [], [], {}
    seen = set()
    for files in groups:
        if provider == "Marilux" and "acquisition.json" in files:
            from quantlab.history_acquisition import verify_prepared

            verify_prepared(files, through, observed)
        series, retrieved, volume, basis, diagnostics = normalize(provider, files, observed)
        if not series or series.keys() & panels.keys():
            raise ValueError("Supply nonempty groups of distinct funds from a single provider")
        for symbol, panel in series.items():
            bars = panel["bars"]
            if not bars or date.fromisoformat(bars[-1]["date"]) > through:
                raise ValueError(f"Missing bars or data beyond the requested cutoff for {symbol}")
            last = date.fromisoformat(bars[-1]["date"])
            if date.fromisoformat(bars[0]["date"]).year < 1993:
                raise ValueError("Bar predates ETF universe")
            if calendar.is_session(last) and calendar.session_close(last) > retrieved:
                raise ValueError(f"{symbol} retrieval predates its final close")
            if any(date.fromisoformat(event["date"]) > through
                   for kind in ("splits", "dividends") for event in panel[kind]):
                raise ValueError(f"Action beyond the requested cutoff for {symbol}")
            identity = tuple((row["date"], *(Decimal(row[k]) for k in ("open", "high", "low", "close", "volume")))
                             for row in bars)
            if identity in seen:
                raise ValueError("Repeated price and volume history across funds")
            seen.add(identity)
        panels.update(series)
        sources.append(dict(symbols=sorted(series), volume_basis=volume, retrieval_upper_bound_utc=retrieved.isoformat(),
                            files={name: digest(data) for name, data in files.items()}))
        if schema != 1:
            sources[-1]["retrieval_basis"] = basis
            evidence.update(diagnostics)
        if provider == "EODHD":
            receipt = json.loads(files["receipt.json"])
            if receipt.get("flags") or receipt.get("status") != "collected":
                issues.append("EODHD receipt requires review")
    if not panels:
        raise ValueError("No historical inputs")
    extended = bool(panels.keys() - STARTS.keys())
    if schema is None:
        schema = 3 if extended else 2
    if (schema == 3) != extended or extended and (provider != "EODHD" or len(sources) != 1):
        raise ValueError("Sector and industry ETFs require a separate schema 3 EODHD receipt")
    if schema == 2 and len(sources) > 1:
        retrieval_days = {datetime.fromisoformat(source["retrieval_upper_bound_utc"]).astimezone(NEW_YORK).date()
                          for source in sources}
        if len(retrieval_days) > 1 or any(s["retrieval_basis"] == "import_upper_bound" for s in sources):
            issues.append("A common retrieval day is unconfirmed across groups")

    funds = {}
    panel_dates = {}
    for symbol in (sorted(panels) if extended else STARTS):
        panel = panels.get(symbol)
        bars = panel["bars"] if panel else []
        dates = [date.fromisoformat(row["date"]) for row in bars]
        panel_dates[symbol] = dates
        span = coverage(symbol, dates, through=through)
        checks = None
        if panel:
            checks = validate_history(bars, panel["dividends"], panel["splits"])
            if panel["actions"] == "missing":
                # Empty event tables would imply zero payouts. Do not attest to that.
                checks = dict(status="UNVERIFIED", reason="missing action coverage")
        details = evidence.get(symbol, {})
        flagged = any(details.get(k) for k in ("gaps", "flagged_responses", "receipt_review"))
        passed = not flagged and span["status"] == "PASS" and checks and checks["status"] == "PASS"
        status = "PASS" if passed else "REVIEW"
        funds[symbol] = dict(status=status, coverage=span, validation=checks,
                             actions=panel["actions"] if panel else None)
        if schema != 1 and panel:
            funds[symbol]["evidence"] = details
            funds[symbol]["cash_diagnostics"] = _diagnostics(panel, checks)
    overlap = (archive_overlap if extended else panel_coverage)(panel_dates, through=through)
    status = "REVIEW" if issues or any(v["status"] != "PASS" for v in funds.values()) else "PASS"
    manifest = dict(schema=schema, purpose="historical_quality_only", provider=provider,
                    funds_present=len(panels), funds_passing=sum(f["status"] == "PASS" for f in funds.values()),
                    observed_at_utc=observed.isoformat(), through=through.isoformat(),
                    calendar="XNYS", calendar_version=version("exchange-calendars"),
                    common_sessions=overlap["common_sessions"], common_first=overlap["common_first"],
                    common_last=overlap["common_last"],
                    sources=sources, issues=issues, status=status, funds=funds,
                    normalized_sha256=digest(json_bytes(panels)))
    if schema != 1:
        manifest["panel"] = overlap
    if extended:
        manifest["research_authorized"] = False
    return manifest, panels


def capture(home, provider, folders, through, issuer=None):
    if not 1 <= len(folders) <= len(STARTS) or (provider == "EODHD" and len(folders) != 1):
        raise ValueError("Use up to ten distinct export groups or a single EODHD receipt")
    groups = [read_sources(provider, folder, issuer) for folder in folders]
    manifest, panels = _build(provider, groups, through, now())
    return _publish(home, "snapshots", manifest, [*groups, {"panel": json_bytes(panels)}])


@contextmanager
def _writer(home, collection):
    """Serialize lookup and publication, including retries of the same owner filing."""
    root = home / "history"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _directory(root)
    _sync(home)
    with os.fdopen(os.open(root / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        objects, captures = root / "objects", root / collection
        for directory in (objects, captures):
            directory.mkdir(mode=0o700, exist_ok=True)
            _directory(directory)
        yield captures


def _store(captures, manifest, groups):
    key = digest(json_bytes(manifest))
    # A retry must verify any existing receipt before writing its objects.
    # Otherwise it could silently replace a missing ledger or approval.
    target = captures / key
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    objects = captures.parent / "objects"
    for files in groups:
        for data in files.values():
            _put(objects, data)
    _sync(objects)
    _sync(captures.parent)
    # Exclusive publication is the commit point. Unreferenced objects are never visible as captures.
    record(target, manifest)
    return key, manifest


def _publish(home, collection, manifest, groups):
    with _writer(home, collection) as captures:
        return _store(captures, manifest, groups)


def verify(home, key, *, current=False):
    root = _directory(home / "history")
    raw = _blob(root / "snapshots", key)
    manifest = json.loads(raw)
    groups = [{name: _blob(root / "objects", sha) for name, sha in source["files"].items()}
              for source in manifest["sources"]]
    stored = _blob(root / "objects", manifest["normalized_sha256"])
    args = (manifest["provider"], groups, date.fromisoformat(manifest["through"]),
            datetime.fromisoformat(manifest["observed_at_utc"]))
    rebuilt, panels = _build(*args, schema=manifest["schema"])
    if json_bytes(rebuilt) != raw or json_bytes(panels) != stored:
        raise ValueError("History replay differs from the original capture")
    if current and manifest["schema"] == 1:
        return _build(*args)[0]
    return manifest


def _scope_arguments(command):
    command.add_argument("--symbols", nargs="+", choices=sorted(STARTS), help="Qualify these ETFs together")
    command.add_argument("--start", type=date.fromisoformat, help="First XNYS close, default 2007-05-30")
    command.add_argument("--through", type=date.fromisoformat, help="Final XNYS close, default capture cutoff")


def arguments(commands):
    actions = commands.add_parser("history", help="Audit private ETF history offline").add_subparsers(
        dest="action", required=True)
    add = actions.add_parser("import", help="Capture and check one provider vintage")
    source = add.add_mutually_exclusive_group(required=True)
    source.add_argument("--marilux", type=Path, action="append", help="Paired export folder, repeat for disjoint groups")
    source.add_argument("--eodhd", type=Path, help="Receipt folder with local EODHD JSON responses")
    add.add_argument("--issuer", type=Path, help="State Street SPY/BIL evidence folder for Marilux")
    add.add_argument("--through", required=True, type=date.fromisoformat)
    listing = actions.add_parser("list", help="List SHA-256 verified manifests")
    listing.add_argument("--staged", action="store_true", help="List quarantined deliveries instead of snapshots")
    stage = actions.add_parser("stage", help="Inventory unpaired Marilux ZIPs and dividend CSVs separately")
    stage.add_argument("--marilux", type=Path, required=True)
    stage.add_argument("--through", required=True, type=date.fromisoformat)
    for name, description in (("qualify", "Check one historical window without authorizing research"),
                              ("dashboard", "Write a private historical quality report")):
        command = actions.add_parser(name, help=description)
        command.add_argument("snapshot")
        command.add_argument("--events", type=Path, help="Independent issuer evidence or EODHD receipt folder")
        command.add_argument("--inventory", help="Optional staged capture ID for separate diagnostics")
        if name == "dashboard":
            command.add_argument("--out", type=Path, required=True, help="New private .html file")
        else:
            _scope_arguments(command)
    batch = actions.add_parser("reconcile", help="Stage and review separate deliveries against one snapshot")
    batch.add_argument("snapshot")
    batch.add_argument("--inventory", action="append", default=[], help="Repeat for each staged inventory ID")
    batch.add_argument("--marilux", type=Path, action="append", default=[], help="Repeat for each new delivery folder")
    batch.add_argument("--through", type=date.fromisoformat, help="Required cutoff for new files")
    batch.add_argument("--events", type=Path, help="Independent issuer evidence or EODHD receipt folder")
    batch.add_argument("--format", choices=("json", "markdown"), default="json")
    compare = actions.add_parser("compare", help="Compare two replayed ETF price snapshots offline")
    compare.add_argument("candidate", help="New snapshot ID")
    compare.add_argument("reference", help="Comparison snapshot ID")
    diagnose = actions.add_parser("diagnose", help="Explain ETF price and adjustment discrepancies offline")
    diagnose.add_argument("candidate", help="Snapshot ID")
    other = diagnose.add_mutually_exclusive_group()
    other.add_argument("--reference", help="Reference snapshot ID for raw prices")
    other.add_argument("--inventory", help="Staged Marilux inventory ID for raw prices")
    other.add_argument("--gld-workbook", type=Path, help="GLD sponsor price archive (.xlsx)")
    diagnose.add_argument("--gld-sha256", help="Require this exact SHA-256 before reading the GLD workbook")
    diagnose.add_argument("--schema", type=int, choices=(1, 2), default=2, help="Use 1 to replay earlier reports")
    for command in (compare, diagnose):
        command.add_argument("--symbols", nargs="+", choices=sorted(ARCHIVE_STARTS), required=True)
        command.add_argument("--start", type=date.fromisoformat, required=True)
        command.add_argument("--through", type=date.fromisoformat, required=True)
        command.add_argument("--all-differences", action="store_true", help="Include all examples and missing dates")
    release = actions.add_parser("release", help="Record explicit approval of an exact passing qualification")
    _scope_arguments(release)
    release.add_argument("snapshot")
    release.add_argument("--events", type=Path, required=True, help="Independent action evidence folder")
    release.add_argument("--approval", type=Path, required=True, help="Dated JSON approval for the reviewed report")
    released = actions.add_parser("verify-release", help="Replay an approved dataset and its original qualification")
    released.add_argument("release")
    released.add_argument("--events", type=Path, required=True, help="Independent action evidence folder")
    check = actions.add_parser("verify", help="Recompute a complete capture")
    check.add_argument("snapshot")
    mode = check.add_mutually_exclusive_group()
    mode.add_argument("--current", action="store_true", help="Also assess verified data under current rules")
    mode.add_argument("--staged", action="store_true", help="Verify a quarantined delivery by its inventory ID")
    check.add_argument("--events", type=Path, help="Independent evidence folder for a staged delivery")


def run(args, home):
    if args.action == "diagnose":
        from quantlab.history_compare import diagnose_snapshot

        report = diagnose_snapshot(home, args.candidate, symbols=args.symbols, start=args.start, through=args.through,
                                   reference=args.reference, inventory=args.inventory, gld_workbook=args.gld_workbook,
                                   gld_sha256=args.gld_sha256, all_differences=args.all_differences, schema=args.schema)
        print(json_bytes(report).decode(), end="")
        return
    if args.action == "compare":
        from quantlab.history_compare import compare_snapshots

        report = compare_snapshots(home, args.candidate, args.reference, symbols=args.symbols,
                                   start=args.start, through=args.through, all_differences=args.all_differences)
        print(json_bytes(report).decode(), end="")
        if report["status"] != "AGREE":
            raise SystemExit(2)
        return
    if args.action in ("release", "verify-release"):
        from quantlab.history_release import publish_release, verify_release

        if args.action == "release":
            report = publish_release(home, args.snapshot, evidence=args.events, approval=args.approval,
                                     symbols=args.symbols, start=args.start, through=args.through)
        else:
            report = verify_release(home, args.release, evidence=args.events)
        print(json_bytes(report).decode(), end="")
        return
    if args.action == "reconcile":
        from quantlab.history_reconcile import markdown, reconcile

        report = reconcile(home, args.snapshot, args.inventory, args.marilux, args.through, args.events)
        print(markdown(report) if args.format == "markdown" else json_bytes(report).decode(), end="")
        return
    if args.action == "verify" and args.staged:
        from quantlab.history_inventory import review_inventory

        print(json_bytes(review_inventory(home, args.snapshot, evidence=args.events)).decode(), end="")
        return
    if args.action == "verify" and args.events:
        raise ValueError("Use verify --staged or qualify for independent action checks")
    if args.action == "stage":
        from quantlab.history_inventory import stage

        key, manifest = stage(home, args.marilux, args.through)
        print(json_bytes(dict(inventory=key, **manifest)).decode(), end="")
        return
    if args.action in ("qualify", "dashboard"):
        _review(args, home)
        return
    if args.action == "list":
        root = home / "history"
        if not root.exists() and not root.is_symlink():
            return
        directory = _directory(root) / ("inventories" if args.staged else "snapshots")
        if not directory.exists() and not directory.is_symlink():
            return
        _directory(directory)
        for path in sorted(directory.iterdir()):
            if path.name.startswith("tmp") and path.is_file() and not path.is_symlink():
                continue  # record() can have an unpublished temporary file during a concurrent import.
            entry = json.loads(_blob(directory, path.name))
            print(path.name, entry["observed_at_utc"], entry["provider"], entry["through"],
                  "STAGED" if args.staged else entry["status"])
        return
    if args.action == "import":
        provider = "Marilux" if args.marilux else "EODHD"
        key, manifest = capture(home, provider, args.marilux or [args.eodhd], args.through, args.issuer)
    else:
        key = args.snapshot
        manifest = verify(home, key, current=args.current)
        if args.current:
            print(json_bytes(dict(verified_snapshot=key, current_assessment=manifest)).decode(), end="")
            return
    print(json_bytes(dict(snapshot=key, **manifest)).decode(), end="")


def _review(args, home):
    from quantlab.history_qualification import qualify

    scope = {}
    if args.action == "qualify":
        scope = dict(symbols=args.symbols, start=args.start, through=args.through)
        if args.inventory and any(value is not None for value in scope.values()):
            raise ValueError("Review staged inventory separately from a scoped qualification")
    report = qualify(home, args.snapshot, evidence=args.events, **scope)
    if args.inventory:
        from quantlab.history_inventory import review_inventory

        report["inventory"] = review_inventory(home, args.inventory, report, args.events)
    if args.action == "qualify":
        print(json_bytes(report).decode(), end="")
        if report["status"] != "PASS":
            raise SystemExit(2)
        return

    from quantlab.dashboard import _private_page
    from quantlab.history_dashboard import render_history_dashboard

    target = args.out.expanduser()
    parent = target.parent.resolve(strict=True)
    if (target.suffix.lower() != ".html" or parent.is_relative_to(home)
            or any((p / ".git").exists() for p in (parent, *parent.parents))):
        raise ValueError("Choose a new private .html file outside the archive and Git checkouts")
    _private_page(parent / target.name, render_history_dashboard(report))
    print(f"{report['status']} · Open {(parent / target.name).as_uri()}")
