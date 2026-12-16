"""Check a decoded, provenance-verified v2 history for one exploratory US ETF window."""

from collections import Counter
from decimal import Context, Decimal, localcontext

from quantlab.history_events import _KNOWN_SPLITS
from quantlab.history_sources import _number
from quantlab.research_engine import _date
from quantlab.world_quality import VENUES


def _identity_and_receipts(history, report):
    blockers, warnings = report["blockers"], report["warnings"]
    listing = history["listing"]
    if history["market"] != "US" or listing["asset_class"] != "ETF" or listing["currency"] != "USD":
        blockers.append("Expected a US ETF quoted in USD")
    if (listing.get("venue") or "").strip().upper() not in VENUES:
        blockers.append("Unsupported trading calendar for listing venue")
    if not (listing.get("isin") or "").strip():
        blockers.append("Missing listing ISIN")
    if any(item["reason"] == "directory_pending" for item in history["source_findings"]):
        blockers.append("Incomplete active or delisted listing evidence")
    if history["rejected_rows"]:
        blockers.append("Rejected source rows cannot be assigned to a reliable date")
    status = history["screen_status"]
    if status not in ("SCREENED", "REVIEW", "BLOCK"):
        blockers.append("Incomplete source screen")
    flags = [f for f in history["source_findings"] if f["severity"] == "BLOCK"]
    if status == "BLOCK" or flags:
        # The v2 exporter admits a blocked history only for removable all-zero bars.
        removed = sum(e["reason"] == "all_zero_price_bar" for e in history["exclusions"])
        if (len(flags) != 1 or flags[0]["reason"] != "invalid_close_or_volume"
                or not removed or flags[0]["occurrences"] != removed):
            blockers.append("Unresolved source block")
    if status != "SCREENED":
        warnings.append(f"Full history screen is {status}. Inspect the scoped checks and original findings.")

    counts = {"eod": len(history["prices"]) + len(history["exclusions"]),
              "div": len(history["distributions"]), "splits": len(history["splits"])}
    receipts = history["receipts"]
    for kind, count in counts.items():
        matches = [r for r in receipts if r["kind"] == kind]
        if len(matches) != 1:
            blockers.append(f"Expected one {kind} response, received {len(matches)}")
            continue
        receipt = matches[0]
        if receipt["source_rows"] != count:
            blockers.append(f"Incomplete {kind} rows")
        if receipt["intake_state"] == "REVIEW":
            warnings.append(f"{kind} intake flagged for review")
        elif receipt["intake_state"] != "STORED":
            blockers.append(f"Unrecognized {kind} intake state")
        if receipt["source_rows"] == 0:
            report["empty_endpoints"].append(kind)
            warnings.append(f"Empty {kind} response from a single provider")


def _prices(history, expected, start, end, report):
    blockers = report["blockers"]
    prices = {}
    observations = Counter()
    for bar in history["prices"]:
        day = bar.get("session")
        try:
            _date(day)
        except ValueError:
            blockers.append(f"Invalid price date {day}")
            continue
        if not start <= day <= end:
            continue
        observations[day] += 1
        try:
            close = Decimal(_number(bar.get("close_price")))
            adjusted = _number(bar.get("adjusted_close"))
            low, opening, high = (Decimal(_number(bar.get(k))) for k in ("low", "open_price", "high"))
            if not low <= min(opening, close) <= max(opening, close) <= high:
                raise ValueError
        except (ValueError, ArithmeticError):
            blockers.append(f"{day} invalid raw or adjusted price")
            continue
        try:
            _number(bar.get("volume"))
        except (ValueError, ArithmeticError):
            blockers.append(f"{day} missing or nonpositive trading volume")
            continue
        prices[day] = dict(date=day, close=format(close, "f"), adjusted_close=adjusted)

    report["observed_sessions"] = len(observations.keys() & expected)
    report["missing_sessions"] = sorted(expected - observations.keys())
    report["extra_sessions"] = sorted(observations.keys() - expected)
    report["duplicate_sessions"] = sorted(day for day, count in observations.items() if count > 1)
    # Keep bad or duplicated observations distinct from dates absent in the source.
    report["unusable_sessions"] = sorted(day for day in observations if day in expected
                                         and (day not in prices or observations[day] > 1))
    for category in ("missing", "extra", "duplicate"):
        dates = report[f"{category}_sessions"]
        if dates:
            blockers.append(f"{len(dates)} {category} sessions starting {dates[0]}")
    return prices


def _split(terms):
    if not isinstance(terms, str):
        raise ValueError
    new, old = terms.split("/")
    with localcontext(Context(prec=30)):
        ratio = Decimal(_number(new)) / Decimal(_number(old))
    if ratio == 1 or len(format(ratio, "f")) > 40:
        raise ValueError
    return ratio


def _events(history, prices, start, end, report):
    def unresolved(day, reason):
        report["unresolved_events"].append(dict(date=day, reason=reason))
        report["blockers"].append(f"{day} {reason}")

    cash, splits = {}, {}
    for field, amounts in (("distributions", cash), ("splits", splits)):
        seen = set()
        for row in history[field]:
            day = row.get("ex_date")
            try:
                _date(day)
            except ValueError:
                unresolved(day, f"Invalid {field} date")
                continue
            # Buyers entering at the opening mark earn only subsequent intervals.
            if not start < day <= end:
                continue
            report["action_counts"][field] += 1
            if day in seen:
                unresolved(day, f"Multiple {field} on one date")
                continue
            seen.add(day)
            if day not in prices:
                unresolved(day, f"{field} without a usable session close")
                continue
            try:
                if field == "distributions":
                    if row.get("currency") != "USD":
                        raise ValueError
                    amounts[day] = Decimal(_number(row.get("original_amount")))
                else:
                    amounts[day] = _split(row.get("terms"))
            except (ValueError, ArithmeticError):
                unresolved(day, f"Invalid {field} terms or units")

    for day in sorted(cash.keys() & splits.keys()):
        unresolved(day, "Simultaneous distribution and split have ambiguous share basis")
    for day, ratio in _KNOWN_SPLITS.get(history["code"], {}).items():
        if start < day <= end and splits.get(day) != ratio:
            unresolved(day, f"Missing or inconsistent known split, expected {ratio} new shares per old share")
    return cash, splits


def assess(history, sessions):
    """Return scoped diagnostics and per-close terms for a caller-supplied XNYS calendar."""
    if len(sessions) < 2 or list(sessions) != sorted(set(sessions)):
        raise ValueError("Expected two or more ordered trading sessions")
    start, end = sessions[0], sessions[-1]
    report = dict(blockers=[], warnings=[], expected_sessions=len(sessions),
                  source_screen=history["screen_status"],
                  action_counts=dict(distributions=0, splits=0), unresolved_events=[], empty_endpoints=[],
                  exclusions=[dict(date=e["original"]["session"], reason=e["reason"])
                              for e in history["exclusions"] if start <= e["original"]["session"] <= end])
    _identity_and_receipts(history, report)
    prices = _prices(history, set(sessions), start, end, report)
    cash, splits = _events(history, prices, start, end, report)
    if report["blockers"]:
        return report, []

    terms = []
    for day in sessions:
        distribution = format(cash[day], "f") if day in cash else "0"
        ratio = format(splits[day], "f") if day in splits else "1"
        terms.append(dict(**prices[day], cash=None if day == start else distribution,
                          split=None if day == start else ratio))
    return report, terms
