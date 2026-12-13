"""A bounded acquisition run. The existing plans, checkpoints and captures are the queue."""

import fcntl
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from quantlab import eodhd_history as h, history
from quantlab.codec import digest, json_bytes
from quantlab.history_coverage import ARCHIVE_STARTS, INDUSTRY_STARTS, SECTOR_STARTS, archive_symbols
from quantlab.history_sources import _json, _read
from quantlab.history_validation import cash_factor_comparison
from quantlab.records import now, record

GROUPS = {"sectors": SECTOR_STARTS, "industries": INDUSTRY_STARTS}
ALL = tuple(SECTOR_STARTS) + tuple(INDUSTRY_STARTS)
AUDITOR = Path(__file__).resolve().parents[2] / "collector/backup/audit_history.py"


def arguments(actions):
    parser = actions.add_parser("queue", allow_abbrev=False, help="Inspect or resume full listing histories")
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--group", choices=GROUPS)
    scope.add_argument("--symbols", choices=ALL, nargs="+")
    parser.add_argument("--max-calls", type=int, help="Enable acquisition, import and backup. Omit for offline status")


def _jobs(home, symbols, through):
    """Use the original name for a matching manual download, including partial ones."""
    selected = archive_symbols(symbols)
    if not set(selected) <= set(ALL):
        raise ValueError("Select sector or industry ETFs")
    specs = {s: h.plan(ARCHIVE_STARTS[s], through, [s]) for s in ALL if s in selected}
    names = {}
    root = h._batch_path(home, "queue").parent
    if any(p.is_symlink() for p in (root, root.parent, root.parent.parent)):
        raise ValueError("Unexpected historical archive link")
    for folder in root.iterdir() if root.exists() else ():
        if folder.name == ".DS_Store":
            continue
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Unexpected historical batch path")
        path = folder / "plan.json"
        if not path.exists() and not path.is_symlink() and all(p.name == ".lock" for p in folder.iterdir()):
            continue  # Interrupted before the first request.
        plan = _json(_read(path))["plan"]
        for symbol in specs.keys() & set(plan["symbols"]):
            spec = specs[symbol]
            if (plan["first"], plan["through"]) == (spec["first"], spec["through"]):
                if symbol in names or plan not in (spec, dict(spec, schema=2)):
                    raise ValueError(f"Ambiguous or changed historical plan for {symbol}")
                specs[symbol] = plan
                names[symbol] = folder.name
    return [(s, names.get(s, f"listing-{s.lower()}-{through:%Y%m%d}"), spec) for s, spec in specs.items()]


def _snapshot(home, result, publish):
    """Lookup and import under the same history lock. A crash after import cannot duplicate a vintage."""
    def find(folder):
        for item in folder.iterdir() if folder.exists() else ():
            if item.name == ".DS_Store" or (item.name.startswith("tmp") and item.is_file() and not item.is_symlink()):
                continue
            manifest = _json(history._blob(folder, item.name))
            if (manifest["provider"] == "EODHD"
                    and manifest["sources"][0]["files"]["receipt.json"] == result["receipt_sha256"]):
                return item.name
        return None

    if publish:
        with history._writer(home, "snapshots") as folder:
            key = find(folder)
            if key is None:
                files = history.read_sources("EODHD", Path(result["delivery"]))
                if digest(files["receipt.json"]) != result["receipt_sha256"]:
                    raise ValueError("Historical receipt changed before import")
                manifest, panels = history._build("EODHD", [files], date.fromisoformat(result["plan"]["through"]), now())
                if manifest["normalized_sha256"] != result["normalized_sha256"]:
                    raise ValueError("Normalized delivery changed before import")
                key, _ = history._store(folder, manifest, [files, {"panel": json_bytes(panels)}])
    else:
        key = find(home / "history/snapshots")
        if key is None:
            return {}
    manifest = history.verify(home, key, current=True)
    if (manifest["normalized_sha256"] != result["normalized_sha256"]
            or manifest["through"] != result["plan"]["through"]):
        raise ValueError("Historical capture differs from queued receipt")
    symbol = result["plan"]["symbols"][0]
    fund = manifest["funds"][symbol]
    checks = fund["validation"]
    gaps = {f["date"] for f in checks["flags"] if f["reason"] == "factor_gap"}
    comparisons = {}
    if gaps:
        panel = _json(history._blob(home / "history/objects", manifest["normalized_sha256"]))[symbol]
        comparisons = {d: row for d, row in cash_factor_comparison(panel).items() if d in gaps}
    return dict(snapshot=key, quality=fund["status"], coverage=fund["coverage"],
                factor_comparisons=comparisons,
                excluded_zero_volume=fund["evidence"].get("excluded_zero_volume", []),
                counts={k: checks[k] for k in ("bars", "dividends", "splits", "returns_checked")},
                flags=checks["flags"], cash_diagnostics=fund["cash_diagnostics"])


def acquire(home, symbols, through, limit=None):
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 200):
        raise ValueError("Set queue --max-calls between 1 and 200")
    jobs = _jobs(home, symbols, through)
    rows = {}
    calls = recovered = 0
    budget = None
    for symbol, batch, spec in jobs:
        folder = h._batch_path(home, batch)
        row = rows[symbol] = dict(batch=batch, first=spec["first"], expected=spec["expected_price_rows"],
                                  status="PENDING", remaining_endpoints=3)
        existing = (folder / "plan.json").exists()
        published = (folder / "delivery").exists()
        allowance = 0 if limit is None or budget else limit - calls - recovered
        if allowance and not published:
            result = h.process(home, batch, spec, min(allowance, 3))
        elif existing:
            result = h.process(home, batch)
        else:
            continue
        if result["plan"] != spec:
            raise ValueError("Queue job differs from saved batch")
        calls += result["calls_this_run"]
        recovered += result["recovered_responses"]
        row.update({k: result[k] for k in ("status", "remaining_endpoints", "warnings")})
        if "receipt_warnings" in result:
            row["receipt_warnings"] = result["receipt_warnings"]
        if result["status"] == "INCOMPLETE":
            budget = result.get("budget") or budget
            row["next_file"] = result["next_file"]
        else:
            row.update(_snapshot(home, result, limit is not None))
    complete = all("snapshot" in row for row in rows.values())
    review = any(row["status"] == "REVIEW" or row.get("quality") == "REVIEW" for row in rows.values())
    totals = {k: sum(row.get("counts", {}).get(k, 0) for row in rows.values())
              for k in ("bars", "dividends", "splits", "returns_checked")}
    return dict(status=("REVIEW" if review else "COLLECTED") if complete else "INCOMPLETE",
                through=str(through), funds=rows, totals=totals, calls_this_run=calls,
                recovered_responses=recovered, budget=budget, research_authorized=False,
                expected_price_rows=sum(row["expected"] for row in rows.values()),
                remaining_endpoints=sum(row["remaining_endpoints"] for row in rows.values()),
                imported=sum("snapshot" in row for row in rows.values()))


def _backup(home):
    program = Path.home() / "Library/Application Support/QuantLab/Backup/bin/backup.py"
    subprocess.run(["/opt/homebrew/bin/python3.13", "-I", "-B", str(program), "--verify"],
                   stdout=subprocess.DEVNULL, check=True)
    return h._backup_status(home, now())


def _check_archive(home):
    """A deleted job must not be treated as new and charged again."""
    status = h._backup_status(home, now())
    base = Path.home() / "Library/Application Support/QuantLab/Backup"
    if not AUDITOR.is_file() or not (base / "bin/backup.py").is_file():
        raise ValueError("Check the historical backup and audit installation")
    check = subprocess.run([sys.executable, "-I", "-B", str(AUDITOR), "--preflight"], stdout=subprocess.PIPE)
    if check.returncode or _json(check.stdout) != dict(preflight="PASS", backups=status):
        raise ValueError("Verify quota and research backups before resuming the queue")


def _audit(report, backups):
    result = subprocess.run([sys.executable, "-I", "-B", str(AUDITOR)], stdout=subprocess.PIPE, check=True)
    audit = _json(result.stdout)
    if (audit["backup_integrity"] != "PASS" or audit["backups"] != backups
            or any(row["snapshot"] not in audit["batches"][row["batch"]]["snapshots"]
                   for row in report["funds"].values())):
        raise ValueError("Backup audit differs from queue results")
    return {k: audit[k] for k in ("backup_integrity", "reservations_matched", "other_reservations")}


def run(args, home):
    symbols = args.symbols or GROUPS.get(args.group, ALL)
    if args.max_calls is None:
        return acquire(home, symbols, args.through)
    if home != Path.home() / ".quantlab" or not home.is_dir() or home.stat().st_mode & 0o077:
        raise ValueError("Use the private backed-up ~/.quantlab archive for acquisition")
    if not 1 <= args.max_calls <= 200:
        raise ValueError("Set queue --max-calls between 1 and 200")
    with os.fdopen(os.open(home / ".eodhd-queue.lock", os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR, 0o600), "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _check_archive(home)
        try:
            report = acquire(home, symbols, args.through, args.max_calls)
            path = home / "history/queue-reports" / (digest(json_bytes(report)) + ".json")
            if not path.exists():
                record(path, report)
            if _read(path) != json_bytes(report):
                raise ValueError("Queue report differs from archive")
        finally:
            # Preserve even a partial chain or a rejected payload for offline investigation.
            backups = _backup(home)
        report.update(backups=backups, report=str(path))
        if report["status"] != "INCOMPLETE":
            report.update(_audit(report, backups))
        return report
