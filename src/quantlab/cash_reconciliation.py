"""Rank staged distribution differences against issuer cash and two raw price paths offline."""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab import action_corrections
from quantlab.action_resolution import _cash
from quantlab.close_uncertainty import _pair
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_events import _cash_gaps, _read_evidence
from quantlab.history_inventory import _replay
from quantlab.history_sources import member_hashes
from quantlab.paired_actions import _compare
from quantlab.research_actions import decimal_text, growth
from quantlab.research_policy import _closes
from quantlab.return_reconstruction import _bp
from quantlab.study_registration import FIRST, LAST, SYMBOLS, protocol
from quantlab.treasury_actions import investigate as treasury_actions

_NEXT = {
    "omission_supported": "Obtain a revised paired delivery and confirm the adjustment against issuer cash.",
    "missing_unresolved": "Check the missing row, simultaneous splits and both feeds' adjustment factors.",
    "amount_conflict": "Verify the declared terms, units and any revisions with the issuer and provider.",
    "adjustment_unresolved": "Review the full staged adjustment path and both neighboring quote intervals.",
    "rounding_both_fit": "Retain both amounts and check the provider's reporting precision.",
    "rounding_staged_only": "Check the provider's rounding before discounting and retain issuer cash separately.",
}


def _classify(terms, paired, reference, fits):
    """Separate cash precision from the fit of rounded, backward-adjusted quotes."""
    if terms["reported"] is None:
        if (fits and paired["supports_omitted_adjustment"] and reference["status"] == "BOUNDED"
                and reference["compatible"]["issuer"] and not reference["zero_cash_compatible"]):
            return "omission_supported"
        return "missing_unresolved"
    if terms["classification"] != "compatible_with_rounding":
        return "amount_conflict"
    if not fits or not paired["staged_compatible"] or paired["issuer_compatible"] is None:
        return "adjustment_unresolved"
    return "rounding_both_fit" if paired["issuer_compatible"] else "rounding_staged_only"


def _returns(prior, close, ratio, amount, staged):
    """Compare two cash scenarios using exactly the same pair of raw closes."""
    full = growth(prior, close, amount, ratio)
    modeled = growth(prior, close, staged, ratio)
    change = full - modeled
    basis = prior - ratio * amount
    discount = ratio * close / basis if basis > 0 else None
    return change, full / modeled, dict(
        prior=decimal_text(prior), close=decimal_text(close),
        issuer_return_bp=_bp(full - 1), staged_scenario_return_bp=_bp(modeled - 1),
        issuer_minus_staged_bp=_bp(change), terminal_relative_bp=_bp(full / modeled - 1),
        direction_changed=(full > 1) - (full < 1) != (modeled > 1) - (modeled < 1),
        issuer_backward_minus_economic_bp=_bp(discount - full) if discount is not None else None)


def _terminal(prices, cash, splits):
    """Reinvest all cash, in ex-date share units, independently of the difference list."""
    units = Fraction(1) / prices[next(iter(prices))]
    for day in sorted(cash.keys() | splits.keys()):
        units *= splits.get(day, 1)
        units += units * cash.get(day, 0) / prices[day]
    return units * prices[next(reversed(prices))]


def _fund(symbol, days, bars, paired, issuer, staged, splits, reference, weights):
    """Use original amount strings to preserve the printed precision of each source."""
    def window(rows):
        return {d: Fraction(v) for d, v in rows.items() if days[0] < d <= days[-1]}

    cash, raw = window(issuer), window(staged)
    check = _compare(days, paired, cash, raw, splits)
    prices = dict(marilux=_closes(paired), eodhd=_closes(bars))
    if any(list(path) != days for path in prices.values()):
        raise ValueError("Require aligned price sessions")
    prior = {d: p for p, d in pairwise(days)}
    affected = sorted(name for name, allocation in weights.items() if Fraction(allocation.get(symbol, 0)))
    findings = []
    ratios = {name: [] for name in prices}
    reconstruction = check["reconstruction"]["staged_omitting_absent"]
    fits = reconstruction["outside"] == 0
    # A price-model failure can occur without any difference between the
    # two reported cash amounts. Keep that evidence outside the row filter.
    issues = list(_cash_gaps(symbol, days[1], sorted(cash), days[-1]))
    if not fits:
        issues.append(f"Staged adjustment misses {reconstruction['outside']} closes "
                      f"from {reconstruction['first_outside']} to {reconstruction['last_outside']}")
    excluded, unbounded = [], []
    for day in sorted(cash):
        event = reference["events"][day]
        if event["status"] != "BOUNDED":
            unbounded.append(day)
        elif not event["compatible"]["issuer"]:
            excluded.append(day)
    for day, fit in check["cash_findings"].items():
        terms = _cash(dict(reported_cash=staged.get(day), independent_cash=issuer[day]), {"dividend_mismatch"})
        event = reference["events"][day]
        label = _classify(terms, fit, event, fits)
        interval = check["events"][day]
        feeds, impacts = {}, []
        for name, path in prices.items():
            delta, ratio, feeds[name] = _returns(path[prior[day]], path[day], splits.get(day, 1),
                                                 cash[day], raw.get(day, 0))
            impacts.append(abs(delta))
            ratios[name].append((day, ratio))
        impact = max(impacts)
        findings.append((impact, dict(
            symbol=symbol, date=day, prior_date=prior[day], classification=label, next_step=_NEXT[label],
            affected_portfolios=affected, absolute_impact_bp=_bp(impact), feeds=feeds,
            cash=terms, paired_fit=fit, eodhd_fit=event, new_per_old=str(splits.get(day, 1)),
            paired_interval={k: interval.get(k) for k in ("status", "cash_low", "cash_high")},
            staged_scenario="recorded" if day in raw else "omit_missing_payment")))

    summary = {}
    for name, path in prices.items():
        full, amounts, low, high = (Fraction(1),) * 4
        for day, ratio in ratios[name]:
            full *= ratio
            if day in raw:
                amounts *= ratio
                low *= min(1, ratio)
                high *= max(1, ratio)
        if full != _terminal(path, cash, splits) / _terminal(path, raw, splits):
            raise ValueError("Cash decomposition disagrees with reinvested holdings")
        summary[name] = dict(terminal_relative_bp=_bp(full - 1), amounts_only_relative_bp=_bp(amounts - 1),
                             amounts_only_spread_bp=_bp(high / low - 1))
    # Content-addressed, review-only scenario for cash CSVs without native snapshot actions.
    # Keep this separate from any recorded corrections to the EODHD pilot.
    def ledger_key(rows):
        return digest(json_bytes({d: decimal_text(v) for d, v in rows.items()}))

    scenario = dict(symbol=symbol, status="PROPOSED_ONLY", basis="ex_date_usd_per_new_share",
                    original_ledger_sha256=ledger_key(raw), overlay_ledger_sha256=ledger_key(cash),
                    changes=[dict(date=d, before=staged.get(d), after=issuer[d])
                             for d in check["cash_findings"]])
    return findings, dict(issuer_ex_dates=len(cash), staged_ex_dates=len(raw), staged_path_fits=fits,
                          adjustment_check=reconstruction, review_issues=issues,
                          reference_issuer_excluded=excluded, reference_unbounded=unbounded,
                          issuer_split_gaps=reference["issuer_split_gaps"], payment_issues=reference["payment_issues"],
                          reference_flags=reference["flags"], conditional_splits=check["conditional_splits"],
                          impacts=summary, scenario=scenario)


def _heads(home, reference):
    heads = action_corrections.tips(home)
    return {s: heads.get((reference, s)) for s in SYMBOLS}


def investigate(home, reference, paired_inventory, dividend_inventory, issuer):
    """Rebuild a private review from immutable inventories and the verified pilot."""
    review = treasury_actions(home, reference, issuer)
    root = home / "history"
    manifest = json.loads(_blob(root / "snapshots", reference))
    panels = json.loads(_blob(root / "objects", manifest["normalized_sha256"]))
    start, end = date.fromisoformat(FIRST), date.fromisoformat(LAST)
    _, days = _window(SYMBOLS, start, end, manifest["through"])
    files, _, staged, _ = _replay(home, dividend_inventory, manifest)
    source, key, ledgers = _read_evidence(issuer, manifest)
    if (source != "issuer" or key != review["issuer_sha256"] or (review["start"], review["through"]) != (start, end)):
        raise ValueError("Issuer evidence or study dates changed during reconciliation")
    originals = {sha for funds in ledgers.values() for term in funds.values()
                 for sha in (term.sha256, *term.documents)}
    if originals.intersection({digest(data) for data in files.values()} | member_hashes(files.items())):
        raise ValueError("Staged files reused as issuer evidence")
    paired = _pair(home, paired_inventory, manifest, days, originals)
    for paths in (paired, {s: panels[s]["bars"] for s in SYMBOLS}):
        if len({tuple(_closes(paths[s]).values()) for s in SYMBOLS}) != len(SYMBOLS):
            raise ValueError("Repeated price history across study funds")

    rules = protocol()
    heads = _heads(home, reference)
    funds, ranked = {}, []
    for symbol in SYMBOLS:
        ledger = ledgers[symbol]["dividends"]
        panel = panels[symbol]
        splits = {r["date"]: Fraction(r["ratio"]) for r in panel["splits"]}
        rows, fund = _fund(symbol, days, panel["bars"], paired[symbol], ledger.rows, staged.get(symbol, {}),
                           splits, review["funds"][symbol], rules["weights"])
        ranked.extend(rows)
        decisions = []
        if heads[symbol]:
            receipt = action_corrections.replay(home, heads[symbol])
            decisions = [{k: item[k] for k in ("date", "kind", "status", "before", "after")}
                         for item in action_corrections.in_scope(receipt, FIRST, LAST, manifest["through"])]
        funds[symbol] = dict(**fund, issuer_ledger_sha256=ledger.sha256, reference_decisions=decisions)
    if heads != _heads(home, reference):
        raise ValueError("Reference correction history changed during reconciliation")
    findings = [row for _, row in sorted(ranked, key=lambda pair: (-pair[0], pair[1]["symbol"], pair[1]["date"]))]
    inputs = dict(reference=reference, paired_inventory=paired_inventory, dividend_inventory=dividend_inventory,
                  issuer_sha256=key, reference_correction_heads=heads, protocol_sha256=digest(json_bytes(rules)))
    proposal = dict(version=1, **inputs, scenarios={s: f["scenario"] for s, f in funds.items()})
    return dict(schema=2, status="REVIEW", research_authorized=False, study_authorized=False,
                corrections_applied=False, payment_dates_verified=False, study=rules["study"], **inputs,
                proposal_sha256=digest(json_bytes(proposal)), proposal_version=proposal["version"],
                start=FIRST, through=LAST, sessions=len(days), split_basis=review["split_basis"],
                capture_issues=review["capture_issues"], counts=dict(Counter(row["classification"] for row in findings)),
                findings=findings, funds=funds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--reference", required=True)
    parser.add_argument("--paired-inventory", required=True)
    parser.add_argument("--dividend-inventory", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    sys.stdout.buffer.write(json_bytes(investigate(**vars(parser.parse_args()))))
    raise SystemExit(2)
