"""Read-only sensitivity analysis of the initial SPY/BIL review using a fixed warehouse version."""
import argparse
import json
from datetime import datetime
from decimal import Decimal as D, ROUND_DOWN, localcontext
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import warehouse as w

q, b, c = w.q, w.b, w.c


def sensitivity(primary, bars, rows, split):
    """Isolate flagged volume changes on primary closes. Never adjust a stored value."""
    cash = [r for (field, _), r in rows.items() if field == "cash"]
    paired = [r for r in cash if r["gap"] is not None]
    summary = dict(
        events=len(cash), paired=len(paired), flagged=sum(r["flag"] for r in cash),
        nearest_5dp=sum(r["rounding"] for r in paired),
        truncated_5dp=sum(r["primary"].quantize(D(".00001"), rounding=ROUND_DOWN)
                          == r["secondary"] for r in paired),
        largest_abs_gap_usd=max((abs(r["gap"]) for r in paired), default=None),
        largest_abs_gap_bp=max((abs(r["cash_gap_bp"]) for r in paired
                                if r["cash_gap_bp"] is not None), default=None),
    )
    if split:
        return dict(cash=summary, volume=None)
    flagged = {day for (field, day), row in rows.items() if field == "volume" and row["flag"]}
    days = sorted(primary.keys() & bars.keys())
    windows = []
    for end in range(20, len(days) + 1):
        window = days[end-20:end]
        if not flagged.intersection(window):
            continue
        base = median(primary[d][3] * primary[d][4] for d in window)
        changed = median(primary[d][3] * (bars if d in flagged else primary)[d][4] for d in window)
        windows.append(dict(through=window[-1], primary_median_usd=base, substituted_median_usd=changed,
                            gap_pct=100 * (changed / base - 1),
                            changed_screen=(base < 10_000_000) != (changed < 10_000_000)))
    return dict(cash=summary, volume=dict(flagged=len(flagged), affected_windows=windows))


def read_pair(db, receipt, symbol, calendar):
    params = [receipt, symbol]
    sources = db.execute("SELECT kind, included_rows FROM sources WHERE receipt=? AND symbol=?", params).fetchall()
    b.require(sorted(k for k, _ in sources) == sorted(c.ENDPOINTS), "missing or duplicated endpoints")
    series = db.execute("""SELECT session::VARCHAR, open_price, high, low, close_price, volume, adjusted_close
                           FROM bars WHERE receipt=? AND symbol=? ORDER BY session""", params).fetchall()
    actions = db.execute("""SELECT session::VARCHAR, kind, usd FROM actions
                            WHERE receipt=? AND symbol=?""", params).fetchall()
    bars = {day: (*row[:4], D(row[4]), row[5]) for day, *row in series}
    cash = {day: value for day, kind, value in actions if kind == "div"}
    splits = {day for day, kind, _ in actions if kind == "splits"}
    b.require(len(bars) == len(series) and len(cash) + len(splits) == len(actions)
              and dict(sources) == dict(eod=len(bars), div=len(cash), splits=len(splits)),
              "inconsistent endpoint counts")
    first, last = min(bars, default=None), max(bars, default=None)
    b.require(bars and list(bars) == [d for d in calendar if first <= d <= last]
              and cash.keys() <= bars.keys(), "invalid session coverage")
    return bars, cash, bool(splits)


def review(root, pin, version):
    manifest = w.load(root, version)
    b.require(manifest["calendar"] == c.CALENDAR_SHA256, "unknown calendar")
    calendar = w.hashed(c.CALENDAR, manifest["calendar"]).decode("ascii").splitlines()
    ends = q.weekly_ends(calendar)
    digest = manifest["reference"]
    b.require(digest == (pin / "reference.sha256").read_text().strip(), "wrong comparison pin")
    # Isolate the initial reference from later, potentially sampled comparisons.
    with TemporaryDirectory() as tmp:
        (Path(tmp) / "reference.json").write_bytes(w.hashed(pin / "reference.json", digest))
        (Path(tmp) / "reference.sha256").write_text(digest)
        ref, _ = q.reference(Path(tmp), calendar)
    batches = manifest["batches"]
    keys = sorted(batches, key=lambda k: (datetime.fromisoformat(batches[k]["completed"]), k))
    result = dict(manifest=version, snapshot=manifest["snapshot"], reference=digest,
                  baseline=keys[0], latest=keys[-1], captures=len(keys), checks={})
    with w.connect(root, version) as db, localcontext(prec=80):
        for key in dict.fromkeys((keys[0], keys[-1])):
            check = dict(receipt=batches[key]["receipt"], completed=batches[key]["completed"], symbols={})
            result["checks"][key] = check
            for symbol in c.SYMBOLS:
                bars, cash, split = read_pair(db, check["receipt"], symbol, calendar)
                cross, rows = w.investigate.findings(symbol, ref, bars, cash, split, ends)
                flags = [dict(field=field, day=day, **row) for (field, day), row in rows.items() if row["flag"]]
                check["symbols"][symbol] = dict(
                    flags=flags, split=split, sessions=cross["sessions"], first=cross["first"], last=cross["last"],
                    returns=cross["returns_checked"], max_return_gap_bp=cross["max_return_gap_bp"]
                    if cross["returns_checked"] else None, return_over_1bp=cross["return_over_1bp"],
                    targets=cross["targets_checked"], changed_targets=cross["changed_targets"],
                    windows=cross["liquidity_windows"], changed_screens=cross["changed_liquidity_screen"],
                    **sensitivity(ref["bars"][symbol], bars, rows, split))
    # Preserve intermediate revision counts and expiry even when the last value matches the first.
    result["history"] = manifest["investigation"]["events"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="Verified warehouse manifest digest (default CURRENT)")
    args = parser.parse_args()
    version = args.version if args.version is not None else (w.ROOT / "CURRENT").read_text().strip()
    print(json.dumps(review(w.ROOT, q.ROOT, version), indent=2, sort_keys=True, default=str))
