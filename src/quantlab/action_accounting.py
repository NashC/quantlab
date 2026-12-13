"""Compare ex-date and payable-date reinvestment on a single verified EODHD capture."""

import argparse
import json
import os
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.action_review import _documents
from quantlab.calendar import xnys
from quantlab.codec import json_bytes
from quantlab.history import _blob, verify
from quantlab.history_coverage import panel_symbols
from quantlab.history_events import _KNOWN_SPLITS, _check, _read_evidence
from quantlab.history_sources import state_street_cash
from quantlab.history_workbooks import _DISTRIBUTIONS, _MONTHS, _sheet
from quantlab.return_reconstruction import _bp, _missing_terms, _suspect_cash_days


def _number(value):
    with localcontext(Context(prec=18)):
        return str(Decimal(value.numerator) / Decimal(value.denominator))


def _workbook_date(raw, ishares):
    """An unavailable date blocks timing only. Never guess a missing payment date."""
    if not isinstance(raw, str):
        return None
    try:
        if ishares:
            if not re.fullmatch(r"[A-Z][a-z]{2} \d\d, \d{4}", raw):
                return None
            return date(int(raw[8:]), _MONTHS.index(raw[:3]) + 1, int(raw[4:6])).isoformat()
        return datetime.strptime(raw, "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


def _dates(files, symbol, cache):
    """Read the payable columns from the same documents checked by _read_evidence."""
    meta = json.loads(files["evidence.json"])["funds"][symbol]["dividends"]
    result = {}
    for period in meta.get("periods", [meta]):
        name = period["file"]
        if symbol in ("BIL", "SPY") and name.lower().endswith(".xlsx"):
            if name not in cache:
                cache[name] = {}
                state_street_cash(files[name], payment_dates=cache[name])
            entries = {d: _workbook_date(raw, False) for d, raw in cache[name].get(symbol, {}).items()}
        elif symbol in ("IEF", "IWM", "EEM", "EFA", "TLT") and name.lower().endswith(".xls"):
            text = files[name].decode("utf-8-sig")
            if "ss:Formula=" in text:
                raise ValueError("Expected original iShares payment fields without formulas")
            rows = _sheet(text, "Distributions")
            if next(rows, []) != _DISTRIBUTIONS:
                raise ValueError("Unknown iShares payment columns")
            entries = {_workbook_date(row[1], True): _workbook_date(row[2], True) for row in rows}
        else:
            continue
        for row in period["rows"]:
            result[row["date"]] = entries.get(row["date"])
    return result


def _timing(cash, issuer, provider):
    issues, matched = {}, {}
    for day in cash:
        left, right = issuer.get(day), provider.get(day)
        if not isinstance(right, str):
            right = None
        else:
            try:
                if date.fromisoformat(right).isoformat() != right:
                    raise ValueError
            except ValueError:
                issues[day] = dict(reason="invalid_payment_date", issuer=left, provider=right)
                continue
        if left is None or right is None:
            reason = "missing_payment_date"
        elif min(left, right) < day:
            reason = "payment_before_ex_date"
        elif left != right:
            reason = "payment_date_conflict"
        else:
            matched[day] = left
            continue
        issues[day] = dict(reason=reason, issuer=left, provider=right)
    return matched, issues


def _ledger(bars, cash, splits, dates):
    """One opening share. Each path earns cash only on shares held at the ex-date."""
    shares = delayed = Fraction(1)
    pending = defaultdict(Fraction)
    rows, breaches = {}, {}
    start = bars[0]
    scale = Fraction(start["close"]) / Fraction(start["adjusted_close"])
    adjusted_peak, adjusted_day = Fraction(0), start["date"]
    peak, peak_day = Fraction(0), start["date"]
    timing = dates is not None
    for prior, bar in pairwise(bars):
        day, close = bar["date"], Fraction(bar["close"])
        ratio = Fraction(splits.get(day, "1"))
        amount = Fraction(cash.get(day, "0"))
        # The ex-date path recognizes a distribution once, on post-split shares.
        before = shares * Fraction(prior["close"])
        eligible = shares * ratio
        shares = eligible + eligible * amount / close
        value = shares * close
        economic = value / before
        adjusted = Fraction(bar["adjusted_close"]) / Fraction(prior["adjusted_close"])
        gap = adjusted - economic
        drift = Fraction(bar["adjusted_close"]) * scale / value - 1
        if abs(drift) > abs(adjusted_peak):
            adjusted_peak, adjusted_day = drift, day
        if abs(gap) * 10000 > 1:
            breaches[day] = _bp(gap)
        paid = credit = Fraction(0)
        if timing:
            # Split outstanding shares only. Older receivables retain their face value.
            delayed *= ratio
            credit = delayed * amount
            if credit:
                pending[dates[day]] += credit
            # If payment falls on a closure, reinvest at the first following close.
            # Same-close reinvestments do not earn that session's distribution.
            paid = sum((pending.pop(d) for d in list(pending) if d <= day), Fraction(0))
            delayed += paid / close
            unpaid = sum(pending.values(), Fraction(0))
            relative = (delayed * close + unpaid) / value - 1
            if abs(relative) > abs(peak):
                peak, peak_day = relative, day
        if amount or ratio != 1 or paid or day in breaches:
            row = dict(close=bar["close"], new_per_old=splits.get(day, "1"),
                       cash_per_new_share=cash.get(day, "0"), ex_shares=_number(shares),
                       economic_bp=_bp(economic - 1), adjusted_minus_economic_bp=_bp(gap))
            if timing:
                row.update(pay_date=dates.get(day), entitlement_usd=_number(credit),
                           reinvested_usd=_number(paid), receivable_usd=_number(unpaid),
                           delayed_shares=_number(delayed))
            rows[day] = row
    return dict(events=rows, daily_gaps_over_one_bp=breaches,
                ex_date_shares=_number(shares),
                adjusted_vs_ex_date_bp=_bp(drift),
                peak_adjusted_vs_ex_date_bp=_bp(adjusted_peak), peak_adjusted_date=adjusted_day,
                drift_over_one_bp=abs(adjusted_peak) * 10000 > 1,
                pay_date=(dict(shares=_number(delayed), receivable_usd=_number(unpaid),
                               pending_usd={d: _number(v) for d, v in pending.items()},
                               relative_to_ex_date_bp=_bp(relative),
                               peak_relative_bp=_bp(peak), peak_date=peak_day) if timing else None))


def _fund(symbol, panel, ledgers, sessions, issuer_pay, provider_pay):
    start, end = sessions[0], sessions[-1]
    bars = [row for row in panel["bars"] if start <= row["date"] <= end]
    if [row["date"] for row in bars] != sessions:
        raise ValueError(f"Need a complete XNYS price history for {symbol}")
    if panel["actions"] != "EODHD reported":
        raise ValueError(f"Need matching price, dividend and split receipt windows for {symbol}")
    checks = _check(symbol, panel, ledgers, sessions, "EODHD")
    dividends, splits = ledgers["dividends"], ledgers.get("splits")
    cash = {d: v for d, v in dividends.rows.items() if start < d <= end}
    ratios = {d: v for d, v in splits.rows.items() if start < d <= end} if splits else {}
    matched, issues = _timing(cash, issuer_pay, provider_pay)
    unsupported = []
    blocked = {}
    suspicious = _suspect_cash_days(symbol, sessions, dividends)
    reported = {r["date"]: r["ratio"] for r in panel["splits"]}
    provider_cash = {r["date"] for r in panel["dividends"]}
    for day in sessions[1:]:
        missing = _missing_terms(ledgers, day)
        if "dividends" in missing or day in suspicious:
            blocked.setdefault("cash_coverage", day)
        if day in provider_cash and day not in cash:
            blocked.setdefault("provider_only_cash", day)
        known = _KNOWN_SPLITS.get(symbol, {}).get(day)
        ratio = Fraction(ratios.get(day, "1"))
        if "splits" in missing:
            unsupported.append(day)
            if day in ratios or day in reported or known is not None:
                blocked.setdefault("unsupported_split", day)
        elif ratio != Fraction(reported.get(day, "1")) or (known is not None and ratio != known):
            blocked.setdefault("split_disagreement", day)
    path = None if blocked else _ledger(bars, cash, ratios, None if issues else matched)
    return dict(action_basis="BLOCKED" if blocked else "CONDITIONAL" if unsupported else "ISSUER_COVERED",
                intervals=len(sessions) - 1, uncovered_split_intervals=len(unsupported),
                first_uncovered_split=unsupported[0] if unsupported else None,
                first_blockers=blocked, distributions=len(cash), matched_payment_dates=len(matched),
                payment_issues=issues, matched_dates=matched, independent_events=checks, ledger=path,
                payment_timing="WITHHELD" if blocked or issues else "MODELED")


def audit(home, snapshot, issuer, *, start, through, symbols=None):
    manifest = verify(home, snapshot, current=True)
    if manifest["provider"] != "EODHD":
        raise ValueError("Expected EODHD price and action data")
    objects = home / "history" / "objects"
    panels = json.loads(_blob(objects, manifest["normalized_sha256"]))
    selected = set(panels) if symbols is None else set(panel_symbols(symbols))
    if not selected or not selected <= panels.keys():
        raise ValueError("Select funds present in the EODHD snapshot")
    source, key, ledgers = _read_evidence(issuer, manifest)
    if source != "issuer":
        raise ValueError("Expected issuer action records")
    files = _documents(issuer, source, key)
    if not date(1993, 1, 1) <= start < through <= date.fromisoformat(manifest["through"]):
        raise ValueError("Expected at least two ordered closes within the snapshot")
    sessions = [d.date().isoformat() for d in xnys(start, through).sessions_in_range(start, through)]
    if len(sessions) < 2 or sessions[0] != start.isoformat() or sessions[-1] != through.isoformat():
        raise ValueError("Expected XNYS session endpoints")
    funds, cache = {}, {}
    review = bool(manifest["issues"])
    for symbol in sorted(selected):
        panel = panels[symbol]
        if "dividends" not in ledgers.get(symbol, {}):
            raise ValueError(f"Missing issuer cash record for {symbol}")
        group = next(g for g in manifest["sources"] if symbol in g["symbols"])
        name = f"{symbol}-div.json"
        if name not in group["files"]:
            raise ValueError(f"Missing EODHD dividend response for {symbol}")
        reported = json.loads(_blob(objects, group["files"][name]))
        provider_pay = {r["date"]: r.get("paymentDate") for r in reported}
        item = _fund(symbol, panel, ledgers[symbol], sessions, _dates(files, symbol, cache), provider_pay)
        details = manifest["funds"][symbol]
        item.update(source_status=details["status"], source_flags=details["evidence"],
                    source_validation=details["validation"])
        funds[symbol] = item
        if (item["action_basis"] != "ISSUER_COVERED" or item["payment_issues"]
                or item["independent_events"]["status"] != "PASS" or details["status"] != "PASS"
                or item["ledger"]["daily_gaps_over_one_bp"] or item["ledger"]["drift_over_one_bp"]):
            review = True
    return dict(schema=1, purpose="corporate_action_accounting", research_authorized=False,
                status="REVIEW" if review else "COMPARED", snapshot=snapshot, issuer_sha256=key,
                start=sessions[0], through=sessions[-1], source_issues=manifest["issues"], funds=funds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    parser.add_argument("--symbols", nargs="+", help="Replay a subset with complete prices and issuer cash records")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    result = audit(**vars(parser.parse_args()))
    print(json_bytes(result).decode(), end="")
    if result["status"] != "COMPARED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
