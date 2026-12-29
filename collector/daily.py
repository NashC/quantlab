"""Collect a single private, post-close EODHD vintage using the shared Pi account."""
import argparse
import json
import os
import shutil
import sys
from datetime import date
from pathlib import Path

if __name__ == "__main__":
    # Under python -I, allow only the installed sibling modules outside the stdlib.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect
import daily_audit
import universe


def check_activation(root, today):
    # A lost mount or partial restore must never become a fresh baseline.
    marker = root / "daily-start.txt"
    if (not marker.is_file() or marker.is_symlink()
            or any(not (root / name).is_dir() or (root / name).is_symlink()
                   for name in ("weeks", "calls", "days", "daily-index"))
            or not (root / ".quota.json").is_file()
            or not any((root / "weeks").glob("*/receipt.json"))):
        raise collect.Reject("Missing daily deployment state")
    try:
        raw = marker.read_bytes()
        start = date.fromisoformat(raw.decode("ascii").strip())
        if raw != f"{start}\n".encode() or not date(2026, 1, 1) <= start <= today:
            raise ValueError
    except ValueError:
        raise collect.Reject("Invalid daily activation date") from None
    if any(p.name < str(start) for p in (root / "days").iterdir()):
        raise collect.Reject("Activation postdates daily history")


def run(root: Path, *, deployed=False) -> str:
    """Only today's session can be collected. Never reconstruct missed observations."""
    with collect.account(root) as quota:
        clock = collect.now()
        today = clock.astimezone(collect.NY).date()
        if deployed:
            check_activation(root, today)
        start, cutoff = daily_audit.window(today)
        if not start <= clock < cutoff:
            return "outside daily window"
        dates = daily_audit.trading_dates(today)
        if dates is None:
            return "market closed"

        folder = root / "days" / str(today)
        previous = daily_audit.latest(root, today, quota)
        if previous == folder:
            status = collect.read(folder / "receipt.json")["status"]
            return "already collected (review)" if status == "review" else "already collected"
        if folder.exists() or folder.is_symlink():
            raise collect.Reject("Incomplete daily attempt, review required")

        quota.preflight(len(universe.PLAN), cutoff)
        if shutil.disk_usage(root).free < 5 * 2**30:
            raise collect.Reject("Less than 5 GiB available")
        key = collect.token()
        started = collect.now()
        if not clock <= started < cutoff:
            raise collect.Reject("Clock moved backwards or daily deadline elapsed")
        collect.ensure_directory(folder.parent)
        collect.ensure_directory(folder)
        collect.write(folder / "started.json",
                      dict(started=started.isoformat(), deadline=cutoff.isoformat()))
        try:
            return _capture(quota, key, folder, previous, dates, started, cutoff)
        except Exception as error:
            # Never store raw transport errors, URLs or invalid provider payloads.
            reason = (str(error) if isinstance(error, collect.Reject)
                      else "Invalid response or operational error")
            if not (folder / "receipt.json").exists():
                collect.write(folder / "failure.json", dict(at=collect.now().isoformat(), reason=reason))
            raise collect.Reject(reason) from None


def _capture(quota, key, folder, previous, dates, started, cutoff):
    first, today = dates[0], dates[-1]
    receipt = dict(source="EODHD", purpose="secondary_review", today=today,
                   previous=previous.name if previous else None, sessions=dates,
                   calendar=collect.CALENDAR_SHA256, code=daily_audit.fingerprints(),
                   files={}, flags=[])
    last_received = started
    seen = {}
    for i, (symbol, kind) in enumerate(universe.PLAN):
        name = f"{symbol}-{kind}.json"
        before = len(quota.times)
        raw = collect.fetch(quota, symbol, kind, first, today, key, cutoff,
                            remaining=len(universe.PLAN) - i, not_before=last_received)
        received = collect.now()
        if not last_received <= received < cutoff or received < quota.times[-1]:
            raise collect.Reject("Clock moved backwards or daily response arrived late")
        last_received = received
        data = collect.normalize(raw, kind, dates, today, include_dates=True)
        if kind == "eod":
            universe.check_distinct(seen, symbol, data)
        collect.write(folder / name, raw)
        revision = daily_audit.revision(previous, name, kind, data, dates)
        if revision["review"]:
            receipt["flags"].append(name)
        receipt["files"][name] = dict(
            sha256=collect.sha(raw), received=received.isoformat(),
            attempts=[at.isoformat() for at in quota.times[before:]],
            rows=len(data), first=first, through=today, revision=revision,
        )

    # Splits arrive after prices. Reconcile only once both vintage schedules exist.
    for symbol, kind in universe.PLAN:
        if kind == "splits":
            name = f"{symbol}-eod.json"
            bars = daily_audit._values(folder, name, "eod", receipt)
            receipt["files"][name]["revision"] = daily_audit.revision(
                previous, name, "eod", bars, dates, current=(folder, receipt))
    receipt["flags"] = [key for key, item in receipt["files"].items() if item["revision"]["review"]]
    completed = collect.now()
    if not last_received <= completed < cutoff:
        raise collect.Reject("Clock moved backwards or daily batch arrived late")
    status = "review" if receipt["flags"] else "collected"
    receipt.update(completed=completed.isoformat(), status=status)
    daily_audit.publish(folder, receipt)
    return status


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="Print offline endpoint coverage and budget")
    mode.add_argument("--verify", type=Path, metavar="STATE_DIRECTORY",
                      help="Replay a daily archive offline without writing")
    mode.add_argument("--collect", action="store_true", help="Run under the Pi service account")
    args = parser.parse_args()
    if args.plan:
        print(json.dumps(universe.describe(), indent=2))
    elif args.verify:
        print(json.dumps(daily_audit.verify(args.verify), sort_keys=True))
    else:
        print("EODHD daily secondary feed:", run(Path(os.environ["STATE_DIRECTORY"]), deployed=True))


if __name__ == "__main__":
    try:
        main()
    except collect.Reject as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Daily operation failed. Check private receipts and service status.")
