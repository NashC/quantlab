"""Reconcile original dividend terms across three records and isolate staged price evidence."""

import csv
from collections import Counter
from datetime import date
from fractions import Fraction
from io import StringIO
from itertools import pairwise

from quantlab.action_accounting import _dates
from quantlab.action_review import _documents
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.data_verification import verify_series
from quantlab.history import _blob
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import _replay, _review
from quantlab.history_sources import _json, _number
from quantlab.pilot_actions import audit
from quantlab.pilot_refresh import refresh
from quantlab.return_reconstruction import _bp


def _agreement(issuer, eodhd, marilux):
    if None in (issuer, eodhd, marilux):
        return "missing"
    if issuer == eodhd:
        return "all" if issuer == marilux else "issuer_eodhd"
    if issuer == marilux:
        return "issuer_marilux"
    if eodhd == marilux:
        return "eodhd_marilux"
    return "all_different"


def _omission(previous, day, cash, ratio, bars):
    """Contrast including issuer cash with omitting it, under an explicit provider share ratio."""
    if previous not in bars or day not in bars:
        return None
    left, right = bars[previous], bars[day]
    base = Fraction(left["close"])
    effect = ratio * cash / base
    price = ratio * Fraction(right["close"]) / base
    adjusted = Fraction(right["adjusted_close"]) / Fraction(left["adjusted_close"])
    return dict(prior_close=left["close"], close=right["close"], issuer_cash_effect_bp=_bp(effect),
                adjusted_minus_with_cash_bp=_bp(adjusted - price - effect),
                adjusted_minus_without_cash_bp=_bp(adjusted - price))


def _events(sessions, issuer, eodhd, marilux, panel, paired=()):
    """Compare original cash per new share. A missing row never becomes zero."""
    prior = {b: a for a, b in pairwise(sessions)}
    bars = {row["date"]: row for row in panel["bars"]}
    paired_bars = {row["date"]: row for row in paired}
    ratios = {row["date"]: Fraction(row["ratio"]) for row in panel["splits"]}
    amounts, timing = Counter(), Counter()
    exceptions = {}
    worst = None
    for day in sorted(issuer.keys() | eodhd.keys() | marilux.keys()):
        if not sessions[0] < day <= sessions[-1]:
            continue
        sources = {"issuer": issuer.get(day), "eodhd": eodhd.get(day), "marilux": marilux.get(day)}
        cash = [Fraction(row["cash"]) if row else None for row in sources.values()]
        dates = [row["paid"] if row else None for row in sources.values()]
        value = _agreement(*cash)
        payment = _agreement(*dates)
        if any(t is not None and (not isinstance(t, str) or t < day) for t in dates):
            payment = "invalid"
        amounts[value] += 1
        timing[payment] += 1
        if value == payment == "all":
            continue
        gap = None
        # Use only consecutive XNYS observations and the provider's own split
        # scenario. This is the cash component alone, not a reconstructed return.
        previous = prior.get(day)
        ratio = ratios.get(day, Fraction(1))
        if None not in cash and previous in bars and day in bars:
            gap = (max(cash) - min(cash)) * ratio / Fraction(bars[previous]["close"])
            if gap and (worst is None or gap > worst[0]):
                worst = gap, day
        exceptions[day] = dict(sources=sources, amount=value, payment=payment,
                               conditional_cash_range_bp=_bp(gap) if gap is not None else None)
        if sources["issuer"] and sources["eodhd"] and not sources["marilux"]:
            exceptions[day]["omission_scenario"] = dict(
                previous=previous, provider_ratio=str(ratio),
                eodhd=_omission(previous, day, cash[0], ratio, bars),
                paired=_omission(previous, day, cash[0], ratio, paired_bars))
    return dict(ex_dates=sum(amounts.values()), cash=dict(amounts), payment=dict(timing),
                exceptions=exceptions, largest_conditional_cash_range=(
                    dict(date=worst[1], bp=_bp(worst[0])) if worst else None))


def _staged_prices(symbol, sessions, inventory, prices, eodhd, paired):
    info = inventory["funds"][symbol]["raw"]
    if info is None:
        return None
    invalid = set(info["invalid_bars"])
    staged = [dict(date=d, close=row["close"]) for (ticker, d), row in sorted(prices["raw"].items())
              if ticker == symbol and sessions[0] <= d <= sessions[-1] and d not in invalid]

    def compare(rows):
        current = [dict(date=r["date"], close=r["close"]) for r in rows
                   if sessions[0] <= r["date"] <= sessions[-1]]
        result = verify_series(current, staged, sessions=sessions, fields={"close": "exact"},
                               all_differences=True)
        field = result["fields"]["close"]
        return dict(status=result["status"], compared=field["compared"], differences=field["differences"],
                    dates=[row["date"] for row in field["examples"]], coverage=result["coverage"])

    return dict(invalid=sorted(invalid.intersection(sessions)), eodhd=compare(eodhd), paired=compare(paired))


def reconcile(home, *, batch, eodhd_snapshot, marilux_snapshot, issuer, inventory, start, through, capture_through):
    """Rebuild the pilot. Keep the secondary inventory out of qualification and price pairing."""
    check = refresh(home, batch, eodhd_snapshot, marilux_snapshot, issuer,
                    start=start, through=through, capture_through=capture_through)
    actions = audit(home, eodhd_snapshot, issuer, start=start, through=through)
    staged, manifest, amounts, prices = _replay(home, inventory, None)
    if not through <= date.fromisoformat(manifest["through"]) <= capture_through:
        raise ValueError("Use an inventory covering the study and ending by the requested capture")
    records = _read_evidence(issuer, manifest)
    source, key, ledgers = records
    if source != "issuer" or key != check["issuer_sha256"] or key != actions["issuer_sha256"]:
        raise ValueError("Issuer evidence changed between checks")
    _review(inventory, staged, manifest, amounts, None, records)  # Includes ZIP member reuse checks.
    documents = _documents(issuer, source, key)
    root = home / "history"

    def panels(snapshot):
        # refresh() and audit() have replayed these IDs. Recheck content hashes on each read.
        report = _json(_blob(root / "snapshots", snapshot))
        return report, _json(_blob(root / "objects", report["normalized_sha256"]))

    secondary, provider = panels(eodhd_snapshot)
    _, paired = panels(marilux_snapshot)
    sessions = [d.date().isoformat() for d in xnys(start, through).sessions_in_range(start, through)]
    funds, cache = {}, {}
    for symbol, fund in check["funds"].items():
        links = next(g["files"] for g in secondary["sources"] if symbol in g["symbols"])
        raw = _json(_blob(root / "objects", links[f"{symbol}-div.json"]))
        eodhd = {r["date"]: dict(cash=_number(r["unadjustedValue"]), paid=r.get("paymentDate"))
                 for r in raw if sessions[0] < r["date"] <= sessions[-1]}
        dates = _dates(documents, symbol, cache)
        ledger = ledgers[symbol]["dividends"]
        original = {d: dict(cash=v, paid=dates.get(d)) for d, v in ledger.rows.items()}
        filename = f"{symbol}_dividends.csv"
        # _replay validated the original CSV header, dates, amounts and uniqueness.
        rows = csv.DictReader(StringIO(staged[filename].decode("utf-8-sig"))) if filename in staged else ()
        marilux = {r["ex_date"]: dict(cash=amounts[symbol][r["ex_date"]], paid=r["pay_date"]) for r in rows}
        events = _events(sessions, original, eodhd, marilux, provider[symbol],
                         paired.get(symbol, {}).get("bars", []))
        flags = actions["funds"][symbol]["payments"]
        if set(flags["amount_differences"]) != {
            d for d in original.keys() & eodhd.keys() if Fraction(original[d]["cash"]) != Fraction(eodhd[d]["cash"])
        }:
            raise ValueError("Original payment evidence differs from action audit")
        reference = _staged_prices(symbol, sessions, manifest, prices, provider[symbol]["bars"],
                                   paired.get(symbol, {}).get("bars", []))
        funds[symbol] = dict(paired=fund, distributions=events, staged_cash_file=filename in staged,
                             receipt_sha256=links["receipt.json"],
                             staged_raw=reference, payment_issues=flags["issues"],
                             split_gaps=actions["funds"][symbol]["splits"]["issuer_unverified"])
    return dict(schema=1, purpose="pilot_reconciliation", research_authorized=False,
                start=sessions[0], through=sessions[-1], capture_through=check["capture_through"],
                inventory=inventory, inventory_through=manifest["through"], issuer_sha256=key,
                eodhd_snapshot=eodhd_snapshot, marilux_snapshot=marilux_snapshot,
                refresh_sha256=digest(json_bytes(check)), actions_sha256=digest(json_bytes(actions)),
                pilot_sha256=check["pilot_sha256"], expected_sessions=len(sessions),
                observed_through=check["observed_through"], refresh_status=check["status"],
                blockers=check["blockers"], review_notes=check["review_notes"],
                action_status=actions["status"], action_summary=actions["summary"], funds=funds)
