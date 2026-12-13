"""Audit historical ETF session coverage without modifying or filling source rows."""

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from functools import lru_cache
from itertools import groupby

from quantlab.calendar import xnys

# Earliest targeted closes, not fund formation dates. See HISTORY_COVERAGE.md.
STARTS = {
    "SPY": date(1993, 1, 29),
    "BIL": date(2007, 5, 30),
    "QQQ": date(1999, 3, 10),
    "IWM": date(2000, 5, 26),
    "EFA": date(2001, 8, 17),
    "EEM": date(2003, 4, 11),
    "TLT": date(2002, 7, 26),
    "IEF": date(2002, 7, 26),
    "GLD": date(2004, 11, 18),
    "VNQ": date(2004, 9, 29),
}

# Historical collection and diagnostics only. Changing STARTS would change
# existing panel membership and the hashes of previously captured manifests.
SECTOR_STARTS = {
    **dict.fromkeys(("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"), date(1998, 12, 22)),
    "XLRE": date(2015, 10, 8),
    "XLC": date(2018, 6, 19),
}
INDUSTRY_STARTS = {
    **dict.fromkeys(("KBE", "KIE", "KCE"), date(2005, 11, 15)),
    **dict.fromkeys(("XBI", "XHB", "XSD"), date(2006, 2, 6)),
    **dict.fromkeys(("KRE", "XPH", "XME", "XOP", "XRT"), date(2006, 6, 22)),
    **dict.fromkeys(("XTN", "XHE", "XTL"), date(2011, 1, 27)),
    **dict.fromkeys(("XAR", "XHS", "XSW"), date(2011, 9, 29)),
}
ARCHIVE_STARTS = STARTS | SECTOR_STARTS | INDUSTRY_STARTS


@lru_cache(maxsize=2)
def _calendar(through: date):
    # Reuse the same schedule across a complete audit of the ten funds.
    try:
        return xnys(min(STARTS.values()), through)
    except OverflowError as exc:
        raise ValueError("Unsupported historical cutoff") from exc


def _counts(dates):
    rows = Counter()
    for day in dates:
        if type(day) is not date:
            raise ValueError("Expected session dates without a time component")
        rows[day] += 1
    return rows


def _gaps(expected, present_dates):
    gaps = []
    for present, group in groupby(expected, present_dates.__contains__):
        if present:
            continue
        missing = list(group)
        if not present_dates:
            kind = "entire"
        elif missing[0] == expected[0]:
            kind = "leading"
        elif missing[-1] == expected[-1]:
            kind = "trailing"
        else:
            kind = "internal"
        gaps.append({
            "kind": kind, "first": missing[0].isoformat(), "last": missing[-1].isoformat(),
            "sessions": len(missing),
        })
    return gaps


def coverage(symbol: str, dates: Iterable[date], *, through: date) -> dict:
    """Count distinct XNYS sessions through an inclusive cutoff, irrespective of row order."""
    if symbol not in ARCHIVE_STARTS:
        raise ValueError(f"Unknown historical ETF {symbol}")
    start = ARCHIVE_STARTS[symbol]
    if type(through) is not date or through < start:
        raise ValueError(f"Expected a cutoff date on or after {start} for {symbol}")
    rows = _counts(dates)
    expected = [day.date() for day in _calendar(through).sessions_in_range(start, through)]
    observed = [day for day in expected if day in rows]
    duplicates = {day.isoformat(): count for day, count in sorted(rows.items()) if count > 1}
    unexpected = {day.isoformat(): rows[day] for day in sorted(rows.keys() - set(expected))}

    gaps = _gaps(expected, set(observed))
    return {
        "symbol": symbol, "through": through.isoformat(),
        "status": "REVIEW" if gaps or duplicates or unexpected else "PASS",
        "expected_first": expected[0].isoformat(), "expected_last": expected[-1].isoformat(),
        "observed_first": observed[0].isoformat() if observed else None,
        "observed_last": observed[-1].isoformat() if observed else None,
        "expected_sessions": len(expected), "observed_sessions": len(observed),
        "rows": rows.total(), "missing_sessions": len(expected) - len(observed), "gaps": gaps,
        "duplicate_rows": sum(count - 1 for count in duplicates.values()), "duplicates": duplicates,
        "unexpected_rows": sum(unexpected.values()), "unexpected": unexpected,
    }


def archive_symbols(symbols: Iterable[str] | None) -> tuple[str, ...]:
    if symbols is None:
        return tuple(STARTS)
    requested = tuple(symbols)
    if (not requested or any(not isinstance(s, str) or s not in ARCHIVE_STARTS for s in requested)
            or len(set(requested)) != len(requested)):
        raise ValueError("Expected distinct supported ETF symbols")
    if not STARTS.keys().isdisjoint(requested) and set(requested) - STARTS.keys():
        raise ValueError("Keep sector and industry histories separate from the study panel")
    return tuple(sorted(requested))


def panel_symbols(symbols: Iterable[str] | None) -> tuple[str, ...]:
    selected = archive_symbols(symbols)
    if set(selected) - STARTS.keys():
        raise ValueError("Expected distinct supported ETF symbols from the study panel")
    return selected


def archive_overlap(dates_by_symbol: Mapping[str, Iterable[date]], *, through: date) -> dict:
    """Measure overlap for exactly the sector and industry funds in a receipt."""
    selected = archive_symbols(dates_by_symbol)
    if not STARTS.keys().isdisjoint(selected):
        raise ValueError("Expected sector or industry ETFs")
    start = max(ARCHIVE_STARTS[s] for s in selected)
    if type(through) is not date or through < start:
        raise ValueError(f"Expected a panel cutoff on or after {start}")
    return _overlap(dates_by_symbol, selected, start, through)


def panel_coverage(dates_by_symbol: Mapping[str, Iterable[date]], *, through: date,
                   symbols: Iterable[str] | None = None, start: date | None = None) -> dict:
    """A return needs two adjacent unambiguous closes for every requested ETF."""
    selected = panel_symbols(symbols)
    if start is None:
        start = max(STARTS.values())
    if type(start) is not date or start < max(STARTS[s] for s in selected):
        raise ValueError("Use a session on or after all selected ETF starts")
    if type(through) is not date or through < start:
        raise ValueError(f"Expected a panel cutoff on or after {start}")
    if not isinstance(dates_by_symbol, Mapping) or dates_by_symbol.keys() - STARTS.keys():
        raise ValueError("Expected dates keyed by supported ETF symbols")
    return _overlap(dates_by_symbol, selected, start, through)


def _overlap(dates_by_symbol, selected, start, through):
    calendar = _calendar(through)
    if not calendar.is_session(start):
        raise ValueError("Expected a regular opening session")
    expected = [day.date() for day in calendar.sessions_in_range(start, through)]
    common = set(expected)
    by_symbol = {}
    for symbol in selected:
        counts = _counts(dates_by_symbol.get(symbol, ()))
        usable = {day for day in expected if counts[day] == 1}
        by_symbol[symbol] = _gaps(expected, usable)
        common.intersection_update(usable)

    longest = None
    returns = 0
    for present, group in groupby(expected, common.__contains__):
        if present:
            run = list(group)
            returns += len(run) - 1
            if longest is None or len(run) > longest["sessions"]:
                longest = dict(first=run[0].isoformat(), last=run[-1].isoformat(), sessions=len(run))
    gaps = _gaps(expected, common)
    return {
        "status": "REVIEW" if gaps else "PASS",
        "expected_first": expected[0].isoformat(), "expected_last": expected[-1].isoformat(),
        "expected_sessions": len(expected), "expected_returns": len(expected) - 1,
        "common_first": min(common).isoformat() if common else None,
        "common_last": max(common).isoformat() if common else None,
        "common_sessions": len(common), "common_returns": returns,
        "longest_run": longest, "gaps": gaps, "gaps_by_symbol": by_symbol,
    }
