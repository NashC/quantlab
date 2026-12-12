"""Offline quality review of verified weekly Pi archives. Never authorize a feed or a trade."""
import json
import os
import re
import sys
import tempfile
from datetime import date
from decimal import Decimal as D, localcontext
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backup as b
if not (HERE / "collect.py").is_file():  # Source tree before installation.
    sys.path.insert(0, str(HERE.parent))
import collect as c

FIELDS = ("open", "high", "low", "close", "volume", "adjusted_close")
BP = D("0.0001")
HASH = r"[0-9a-f]{64}"
ROOT = b.LAB / "providers/eodhd"


def reference(root, calendar):
    """Use only separately pinned comparison data. Never inspect the evaluation archive."""
    candidates = [(root / "reference.json", (root / "reference.sha256").read_text().strip())]
    for file in sorted((root / "references").glob("*.json")):
        candidates.append((file, file.stem))
    best = None
    for file, checksum in candidates:
        b.require(file.is_file() and not file.is_symlink(), "invalid reference file")
        raw = file.read_bytes()
        b.require(b.sha(raw) == checksum, "primary reference changed")
        ref = json.loads(raw, parse_float=D)
        days = ref["days"]
        b.require(len(days) >= 200 and days[0] >= "2026-01-01" and
                  days == [d for d in calendar if days[0] <= d <= days[-1]], "bad reference calendar")
        for symbol in c.SYMBOLS:
            bars = ref["bars"][symbol]
            b.require(sorted(bars) == days and set(ref["cash"][symbol]) <= set(days), "bad coverage")
            for day in days:
                row = tuple(c.positive(bars[day][k]) for k in FIELDS)
                op, high, low, close, _, _ = row
                b.require(low <= min(op, close) <= max(op, close) <= high, "bad primary bar")
                bars[day] = row
            ref["cash"][symbol] = {d: c.positive(v) for d, v in ref["cash"][symbol].items()}
        if best is None or (days[-1], ref.get("received", "")) > (
                best[0]["days"][-1], best[0].get("received", "")):
            best = ref, checksum
    return best


def load_week(folder):
    meta = c.read(folder / "receipt.json")
    tables = {}
    for symbol in c.SYMBOLS:
        tables[symbol] = {}
        for kind in c.ENDPOINTS:
            name = f"{symbol}-{kind}.json"
            raw = (folder / name).read_bytes()
            b.require(b.sha(raw) == meta["files"][name]["sha256"], "changed batch")
            tables[symbol][kind] = c.normalize(raw, kind, meta["sessions"], meta["today"])
    return meta, tables


def weekly_ends(calendar):
    return {d for d, following in zip(calendar, calendar[1:])
            if date.fromisoformat(d).isocalendar()[:2] != date.fromisoformat(following).isocalendar()[:2]}


def above(bars, window):
    # Compare the inclusive 200-day mean without rounding a close decision.
    prices = [bars[d][-1] for d in window]
    with localcontext() as ctx:
        ctx.prec = max(v.adjusted() for v in prices) - min(v.as_tuple().exponent for v in prices) + 6
        return prices[-1] * 200 > sum(prices)


def compare(left, right, ends, *, spy, volume_ok=True):
    """Both inputs already have complete calendars. Use common adjacent intervals only."""
    days = sorted(left.keys() & right.keys())
    diff = {k: [] for k in FIELDS[:-1]}
    targets, returns, volumes, screens = [], [], [], []
    checked = windows = 0
    max_bp = D(0)
    for i, day in enumerate(days):
        a, z = left[day], right[day]
        for j, field in enumerate(FIELDS[:5 if volume_ok else 4]):
            if a[j] != z[j]:
                diff[field].append(day)
        if volume_ok and abs(z[4] - a[4]) > a[4] / 100:
            volumes.append(day)
        if i:
            prev = days[i-1]
            delta = abs(a[-1] / left[prev][-1] - z[-1] / right[prev][-1])
            max_bp = max(max_bp, delta / BP)
            if delta > BP:
                returns.append(day)
        if spy and i >= 199 and day in ends:
            checked += 1
            window = days[i-199:i+1]
            if above(left, window) != above(right, window):
                targets.append(day)
        if volume_ok and i >= 19:
            windows += 1
            # A fixed $10,000 leg above 0.1% of median dollar volume.
            def warning(bars):
                return median(bars[d][3] * bars[d][4] for d in days[i-19:i+1]) < 10_000_000
            if warning(left) != warning(right):
                screens.append(day)
    return dict(sessions=len(days), first=days[0] if days else None, last=days[-1] if days else None,
                raw_differences=diff, returns_checked=max(0, len(days)-1),
                max_return_gap_bp=str(round(max_bp, 6)), return_over_1bp=returns,
                targets_checked=checked, changed_targets=targets, volume_comparable=volume_ok,
                volume_over_1pct=volumes, liquidity_windows=windows, changed_liquidity_screen=screens)


def factors(bars, cash):
    """Match EODHD's implied adjustment factors to its own distribution stream."""
    days = sorted(bars)
    bad = []
    for prev, day in zip(days, days[1:]):
        a, z = bars[prev], bars[day]
        expected = 1 - cash.get(day, D(0)) / a[3]
        observed = a[-1] * z[3] / (a[3] * z[-1])
        if expected <= 0 or abs(observed / expected - 1) > BP:
            bad.append(day)
    return bad


def analyze(meta, tables, prior, ref, ends):
    """Record review reasons separately from technical monitoring failures."""
    result = {}
    flags = {}
    critical = {}
    latest = meta["sessions"][-1]
    uncovered = [d for d in meta["sessions"] if d > ref["days"][-1]]
    if uncovered:
        flags["reference_behind"] = [latest]
    for symbol in c.SYMBOLS:
        data = tables[symbol]
        bars, cash = data["eod"], data["div"]
        split = bool(data["splits"])
        cross = compare(ref["bars"][symbol], bars, ends, spy=symbol == "SPY", volume_ok=not split)
        common = set(ref["days"]) & bars.keys()
        expected = ref["cash"][symbol]
        dates = expected.keys() ^ cash.keys() if ref.get("complete_cash", True) else expected.keys() - cash.keys()
        detail = dict(primary=cross, splits=sorted(data["splits"]),
                      cash_date_differences=sorted(common & dates),
                      cash_amount_differences=sorted(d for d in common & expected.keys() & cash.keys()
                                                    if abs(cash[d] - expected[d]) > D("0.000001")),
                      factor_over_1bp=None if split else factors(bars, cash),
                      revisions={k: meta["files"][f"{symbol}-{k}.json"]["revised"] for k in c.ENDPOINTS})
        result[symbol] = detail
        checks = {"primary_close": cross["raw_differences"]["close"],
                  "primary_return": cross["return_over_1bp"], "primary_target": cross["changed_targets"],
                  "liquidity_screen": cross["changed_liquidity_screen"], "factor": detail["factor_over_1bp"],
                  "split": detail["splits"], "cash_dates": detail["cash_date_differences"]}
        if prior:
            old = prior[symbol]
            vintage = compare(old["eod"], bars, ends, spy=symbol == "SPY",
                              volume_ok=not split and not old["splits"])
            detail["previous"] = vintage
            checks.update(previous_target=vintage["changed_targets"], previous_return=vintage["return_over_1bp"],
                          previous_close=vintage["raw_differences"]["close"],
                          previous_liquidity=vintage["changed_liquidity_screen"])
            if vintage["sessions"] < 2:
                checks["insufficient_overlap"] = [latest]
        for key, dates in checks.items():
            if dates:
                critical[f"{symbol}.{key}"] = dates
        for key, dates in dict(volume=cross["volume_over_1pct"], cash=detail["cash_amount_differences"],
                               **detail["revisions"]).items():
            if dates:
                flags[f"{symbol}.{key}"] = dates
        if not cash:
            flags[f"{symbol}.missing_dividends"] = [latest]
        if symbol == "SPY" and not cross["targets_checked"]:
            flags["insufficient_primary_history"] = [latest]
    return dict(through=latest, primary_through=ref["days"][-1], uncovered_recent=uncovered,
                cash_scope="all" if ref.get("complete_cash", True) else "sampled",
                symbols=result, critical=critical, review=flags,
                status="INVESTIGATE" if critical else "REVIEW" if flags else "CLEAR")


def review_week(folder, ref, ends):
    meta, tables = load_week(folder)
    prior = load_week(folder.parent / meta["previous"])[1] if meta["previous"] else None
    with localcontext(prec=80):
        report = analyze(meta, tables, prior, ref, ends)
    report["previous_week"] = meta["previous"]
    return report


def monitor(root, checkpoint):
    calendar = c.CALENDAR.read_bytes()
    b.require(b.sha(calendar) == c.CALENDAR_SHA256, "unexpected calendar")
    sessions = calendar.decode("ascii").splitlines()
    ref, ref_sha = reference(root, sessions)
    code = b.sha(Path(__file__).read_bytes())
    where = root / "quality"
    c.ensure_directory(where)
    b.require(not where.is_symlink(), "invalid report folder")
    state = b.BASE / "quality.json"
    previous = c.read(state) if state.exists() else {}
    through = checkpoint["through"]
    receipts = {path.split("/")[1]: value for path, value in checkpoint["history"].items()
                if re.fullmatch(rf"weeks/{b.DATE}/receipt\.json", path)}
    b.require(max(receipts) == through and re.fullmatch(HASH, checkpoint["snapshot"]), "bad checkpoint")
    if previous:
        b.require(ref["days"][-1] >= previous["primary_through"], "primary coverage rolled back")
    # One immutable file per week and input version. New references only refresh the latest week.
    index = previous.get("reports", {})
    b.require(index.keys() <= receipts.keys(), "quality history lost")
    needed = set(receipts) - index.keys()
    for week, item in index.items():
        b.require(re.fullmatch(rf"{week}-[0-9a-f]{{64}}\.json", item) and
                  b.sha((where / item).read_bytes()) == Path(item).stem.split("-")[-1],
                  "quality report altered")
    if previous.get("reference") != ref_sha or previous.get("monitor") != code:
        needed.add(through)
    if needed:
        with tempfile.TemporaryDirectory(dir=b.BASE, prefix="quality-") as tmp:
            snapshot = checkpoint["snapshot"]
            raw = b.restic("collector", "dump", snapshot, "/collector.tar")
            b.require(b.sha(raw) == checkpoint["digest"], "collector digest mismatch")
            folder = Path(tmp) / "verified"
            history, last = b.inspect_export(raw, folder)
            b.require(last == through and history == checkpoint["history"], "collector history mismatch")
            ends = weekly_ends(sessions)
            for week in sorted(needed):
                report = review_week(folder / "weeks" / week, ref, ends)
                report.update(week=week, receipt_sha256=receipts[week], reference=ref_sha,
                              monitor=code, snapshot=snapshot)
                body = json.dumps(report, sort_keys=True, indent=2).encode()
                name = f"{week}-{b.sha(body)}.json"
                if not (where / name).exists():
                    c.write(where / name, body)
                b.require((where / name).read_bytes() == body, "quality report collision")
                index[week] = name
    latest = c.read(where / index[through])
    b.require(latest["receipt_sha256"] == receipts[through] and latest["reference"] == ref_sha
              and latest["monitor"] == code, "stale quality report")
    # Carry alerts for intervening weeks if the Mac was asleep through multiple collections.
    weeks = sorted(needed) if needed else previous["checked_weeks"]
    b.require(weeks and weeks[-1] == through and set(weeks) <= index.keys(), "stale review set")
    batch = {w: c.read(where / index[w]) for w in weeks}
    critical = {w: r["critical"] for w, r in batch.items() if r["critical"]}
    review = {w: r["review"] for w, r in batch.items() if r["review"]}
    summary = dict(week=through, report=index[through], through=latest["through"],
                   primary_through=latest["primary_through"], uncovered_sessions=len(latest["uncovered_recent"]),
                   status="INVESTIGATE" if critical else "REVIEW" if review else "CLEAR",
                   incident=b.fingerprint(critical or review) if critical or review else None)
    b.save(state, dict(**summary, checked=b.stamp(), checked_weeks=weeks, reports=index, reference=ref_sha, monitor=code,
                       critical=critical, review=review))
    return summary


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps(monitor(ROOT, c.read(b.BASE / "collector.json"))))
    except Exception:
        sys.exit("Quality check failed. Inspect the local reference and verified backup.")
