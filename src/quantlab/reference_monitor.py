"""Scheduled, keyless Treasury reads and offline replay of restored reference series."""

import argparse
import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from quantlab import reference
from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import json_bytes
from quantlab.history import _blob, _directory
from quantlab.records import now


def inventory(home):
    folder = home / "history" / "references"
    if not folder.exists() and not folder.is_symlink():
        return []
    _directory(home / "history")
    result = []
    for path in _directory(folder).iterdir():
        if path.name == ".DS_Store":
            continue
        manifest = json.loads(_blob(folder, path.name))
        result.append((manifest, path.name))
    return result


def collect(home, due):
    """Run under the Mac backup lock. Never treat a manual XML import as a fetch."""
    existing = inventory(home)
    failed = []
    for series in ("curve", "bills"):
        try:
            candidates = [(datetime.fromisoformat(m["observed_at_utc"]), key) for m, key in existing
                          if m["kind"] == "treasury" and m["series"] == series
                          and m["requested_year"] == due.year and m["acquisition"] == "https"]
            if candidates:
                stamp, key = max(candidates)
                if stamp >= due:
                    latest, _ = reference.replay(home, key)
                    # A successful HTTP response may still contain yesterday's file.
                    # Allow one later successful read, even after a delayed wake.
                    retry_at = due + timedelta(hours=2)
                    if latest["last"] >= due.date().isoformat() or not stamp < retry_at <= reference.now():
                        continue
            reference.capture(home, "treasury", series, None, year=due.year)
        except Exception:
            # A failure on one endpoint must not suppress the other or expose response text.
            failed.append(series)
    return {"failed": failed}


def _series(m):
    if m["kind"] == "treasury":
        return m["series"] if m["acquisition"] == "https" else "local_" + m["series"]
    if m["kind"] == "factors":
        return "FF5" if "RMW" in m["fields"] else "FF3"
    if m["kind"] == "flows":
        return m["series"]
    raise ValueError("Unknown reference series")


def _summary(home, group):
    # A backfill of an older year must not displace today's feed. Within a
    # year, use retrieval order so a shortened file remains visible.
    group.sort(reverse=True)
    year, _, key = group[0]
    m, rows = reference.replay(home, key)
    current = {row["date"]: row for row in rows}
    prior = {}
    if len(group) > 1 and group[1][0] == year:
        _, previous = reference.replay(home, group[1][2])
        prior = {r["date"]: r for r in previous}
    changed = sorted(d for d in current.keys() & prior.keys() if current[d] != prior[d])
    removed = sorted(prior.keys() - current.keys())
    # A newly appended day is expected. Inserting a date in history is a revision.
    through = max(prior, default="")
    inserted = sorted(d for d in current.keys() - prior.keys() if d <= through)
    flags = []
    if removed:
        flags.append("Dates removed")
    if changed:
        flags.append("Revised")
    if inserted:
        flags.append("Backfilled")
    if m["kind"] == "flows":
        excluded = sum(r["flow_status"] not in ("estimated", "first_session", "non_session") for r in rows)
        if excluded:
            flags.append(f"{excluded} withheld")
    elif m["kind"] == "treasury":
        if any(r.get("review_52w") or (r["date"] < "2008-06-01" and r.get("coupon_52w_pct") is not None)
               for r in rows):
            flags.append("Check 52-week quotes")
        # Detect an interior hole even if the latest row is complete again.
        fields = [k for k in rows[0] if k.endswith("_pct")]
        if any(a[k] is not None and b[k] is None for a, b in zip(rows, rows[1:]) for k in fields):
            flags.append("Tenor dropped")
        dates = [date.fromisoformat(d) for d in current]
        if (dates[0] - date(dates[0].year, 1, 1)).days > 4 or any(
                (b - a).days > 5 for a, b in zip(dates, dates[1:])):
            flags.append("Check date gaps")
    else:
        if not m.get("crsp_vintage"):
            flags.append("Unknown vintage")
        start, end = max(date(2007, 5, 30), date.fromisoformat(m["first"])), date.fromisoformat(m["last"])
        if start <= end:
            missing = sum(d.date().isoformat() not in current for d in xnys(start, end).sessions_in_range(start, end))
            if missing:
                flags.append(f"{missing} XNYS gaps")
    return dict(series=_series(m), receipt=key, observed=m["observed_at_utc"], last=m["last"],
                rows=m["observations"], flags=flags, changed=len(changed), removed=len(removed),
                inserted=len(inserted), first_revision=min(changed + removed + inserted, default=None),
                previous_receipt=group[1][2] if prior else None), current.keys()


def audit(home):
    """Check every object identity and rebuild the latest pair of each series offline."""
    captures = inventory(home)
    groups = defaultdict(list)
    objects = home / "history" / "objects"
    seen = set()
    for m, key in captures:
        for field in ("source_sha256", "normalized_sha256"):
            sha = m[field]
            if sha not in seen:
                _blob(objects, sha)
                seen.add(sha)
        groups[_series(m)].append((m.get("requested_year", 0), datetime.fromisoformat(m["observed_at_utc"]), key))
    summary, dates = {}, {}
    for name, group in sorted(groups.items()):
        summary[name], dates[name] = _summary(home, group)
    if "bills" in dates and "curve" in dates and dates["bills"] != dates["curve"]:
        for name in ("curve", "bills"):
            summary[name]["flags"].append("Dates differ")
    return dict(captures=len(captures), series=summary)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("--collect-due", type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.collect_due is None:
        report = audit(args.home)
    else:
        due = args.collect_due.astimezone(NEW_YORK)
        if (args.collect_due.tzinfo is None or due > now() or due.weekday() >= 5
                or (due.hour, due.minute, due.second, due.microsecond) != (18, 0, 0, 0)):
            raise ValueError("Expected a completed weekday collection cutoff")
        report = collect(args.home, due)
    print(json_bytes(report).decode(), end="")


if __name__ == "__main__":
    main()
