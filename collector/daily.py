"""Collect a single private, post-close EODHD vintage using the shared Pi account."""
import shutil
from pathlib import Path

import collect
import daily_audit
import universe


def run(root: Path) -> str:
    """Only today's session can be collected. Never reconstruct missed observations."""
    with collect.account(root) as quota:
        clock = collect.now()
        today = clock.astimezone(collect.NY).date()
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
    for i, (symbol, kind) in enumerate(universe.PLAN):
        # Prior retries may have made a complete snapshot impossible.
        if i:
            quota.preflight(len(universe.PLAN) - i, cutoff)
        name = f"{symbol}-{kind}.json"
        raw = collect.fetch(quota, symbol, kind, first, today, key, cutoff)
        received = collect.now()
        if not last_received <= received < cutoff or received < quota.times[-1]:
            raise collect.Reject("Clock moved backwards or daily response arrived late")
        last_received = received
        data = collect.normalize(raw, kind, dates, today)
        collect.write(folder / name, raw)
        revision = daily_audit.revision(previous, name, kind, data, dates)
        if revision["review"]:
            receipt["flags"].append(name)
        receipt["files"][name] = dict(sha256=collect.sha(raw), received=received.isoformat(),
                                      rows=len(data), first=first, through=today, revision=revision)

    completed = collect.now()
    if not last_received <= completed < cutoff:
        raise collect.Reject("Clock moved backwards or daily batch arrived late")
    status = "review" if receipt["flags"] else "collected"
    receipt.update(completed=completed.isoformat(), status=status)
    collect.write(folder / "receipt.json", receipt)
    return status
