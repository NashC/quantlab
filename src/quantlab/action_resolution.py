"""Read-only discrepancy triage over a fully replayed chain of action reviews."""

from collections import Counter, defaultdict
from fractions import Fraction

from quantlab.action_review import _replay_chain
from quantlab.codec import json_bytes


def _cash(row, reasons):
    """Compare printed USD amounts. Silence in an absent feed is not a zero."""
    a, b = row["reported_cash"], row["independent_cash"]
    result = dict(reported=a, independent=b, difference_usd=None)
    if "disappeared_cash" in reasons:
        label = "disappeared"
    elif a is not None and b is not None:
        delta = Fraction(a) - Fraction(b)
        # Accepted inputs have at most 38 decimal places. Keep the exact residual.
        result["difference_usd"] = format(delta, ".38f").rstrip("0").rstrip(".")
        label = "equal" if not delta else "different"
        if delta:
            places = min(len(text.partition(".")[2]) for text in (a, b))
            result["coarser_decimal_places"] = places
            if 2 * abs(delta) * 10 ** places <= 1:
                label = "compatible_with_rounding"
    elif reasons & {"dividend_mismatch", "missing_provider_cash", "missing_independent_cash"}:
        label = "provider_only" if a else "independent_only"
    else:
        label = "no_comparison"
    return dict(result, classification=label)


def _impact(row, cash):
    """Signed gaps. Never subtract rounded display values from an action review."""
    prices = row["returns"]
    if not prices:
        return None
    prior, close = map(Fraction, prices["raw_closes"])
    before, after = map(Fraction, prices["adjusted_closes"])
    observed = after / before
    ratio = Fraction(row["independent_split"] or "1")
    amount = Fraction(row["independent_cash"] or "0")
    economic = ratio * (close + amount) / prior
    basis = prior - ratio * amount
    backward = ratio * close / basis if basis > 0 else None

    # Collapse mechanically identical conventions before interpreting multiple fits.
    fits = set(prices["within_one_bp"])
    if ratio == 1:
        fits.discard("split_only")
    if not amount:
        fits.difference_update(("economic", "backward"))
    label = "multiple_fits" if len(fits) > 1 else next(iter(fits), "unexplained")

    def bp(gap):
        if gap is None:
            return None
        scaled = gap * 10000
        text = format(scaled, ".12g")
        # Keep a near miss and a breach on opposite sides of the 1 bp threshold.
        if abs(Fraction(text)) == 1 and abs(scaled) != 1:
            text = format(scaled, f".{len(str(scaled.denominator)) + 2}g")
        return text

    delta = cash["difference_usd"]
    # A one-sided amount is a sensitivity to including that payment, never a
    # measured difference from an assumed zero in an incomplete ledger.
    single = None
    if cash["classification"] in ("provider_only", "independent_only"):
        single = cash["reported"] or cash["independent"]
    return dict(classification=label, fits=sorted(fits), assumption=prices.get("assumption"),
                adjusted_minus_economic_bp=bp(observed - economic),
                adjusted_minus_backward_bp=bp(observed - backward if backward is not None else None),
                backward_factor_gap_bp=bp(backward / observed - 1 if backward is not None else None),
                cash_difference_bp=bp(ratio * Fraction(delta) / prior if delta is not None else None),
                one_sided_cash_bp=bp(ratio * Fraction(single) / prior if single else None))


def _steps(row, reasons, cash, impact):
    if row["status"] in ("MATCHED", "RESOLVED"):
        return []
    steps = []
    if "dividends" in row["uncovered"]:
        steps.append("Obtain independent ex-date cash coverage.")
    if "splits" in row["uncovered"] or any("split" in reason for reason in reasons):
        steps.append("Verify new shares per old share and the cash basis against split notices.")
    if cash["classification"] == "compatible_with_rounding":
        steps.append("Compare the original distribution precision and documented rounding rules.")
    elif cash["classification"] not in ("equal", "no_comparison"):
        steps.append("Confirm the actual payment, ex-date and cash components with both sources.")
    if (not impact and not row["uncovered"]) or reasons & {
            "missing_session", "action_without_prior_close", "action_without_bar", "inconsistent_ohlc_adjustment"}:
        steps.append("Obtain valid raw and adjusted OHLC for both consecutive sessions.")
    if reasons & {"return_gap", "factor_gap", "nonpositive_factor", "cumulative_factor_drift", "large_move"}:
        fit = impact and impact["classification"]
        if fit == "backward":
            steps.append("Check the provider's prior-close discount convention against the cash return.")
        elif fit in ("price_only", "split_only") and row["independent_cash"]:
            steps.append("Check for an omitted distribution in the adjusted close.")
        else:
            steps.append("Compare adjustment factors, split units and price corrections with the provider.")
    return steps or ["Verify outstanding source and interval checks before repeating the review."]


def _finding(row, review_id):
    reasons = {flag["reason"] for flag in row["flags"]}
    cash = _cash(row, reasons)
    impact = _impact(row, cash)
    return dict(review_sha256=review_id, status=row["status"], reasons=sorted(reasons), flags=row["flags"],
                uncovered=row["uncovered"], cash=cash, reported_split=row["reported_split"],
                independent_split=row["independent_split"], impact=impact,
                next_steps=_steps(row, reasons, cash, impact))


def _revisions(prior, current):
    """Revisions to comparable amounts. Missing observations are never zeroes."""
    changes = {}
    for field in ("reported_cash", "independent_cash", "reported_split", "independent_split"):
        before, after = prior[field], current[field]
        if before is None or after is None or Fraction(before) == Fraction(after):
            continue
        changes[field] = dict(before=before, after=after)
    if (changes and prior["returns"] and current["returns"]
            and not prior["uncovered"] and not current["uncovered"]):
        # Reprice only the changed independent terms using the latest raw pair.
        # The two deliveries can have different prices. Never mix their closes.
        previous, close = map(Fraction, current["returns"]["raw_closes"])

        def proceeds(row):
            return Fraction(row["independent_split"] or "1") * (close + Fraction(row["independent_cash"] or "0"))

        if "independent_cash" in changes or "independent_split" in changes:
            return changes, format(10000 * (proceeds(current) - proceeds(prior)) / previous, ".12g")
    return changes, None


def resolve(home, review_id):
    """Build one timeline per investigated date without pooling delivery vintages."""
    cases = defaultdict(list)
    chain, revisions = [], []
    latest = None
    for receipt in _replay_chain(home, review_id):
        chain.append({k: receipt[k] for k in ("review_sha256", "input_sha256", "evidence_sha256",
                                             "observed_at_utc", "through", "status", "source_warnings")})
        chain[-1]["independent_issues"] = receipt["independent_events"]["issues"]
        for day, row in receipt["observations"].items():
            old = latest and latest["observations"].get(day)
            changes, effect = _revisions(old, row) if old else ({}, None)
            if changes:
                revisions.append(dict(date=day, previous_review=latest["review_sha256"],
                                      review=receipt["review_sha256"], changes=changes,
                                      independent_terms_effect_bp=effect))
            if row["status"] != "MATCHED" or changes or day in cases:
                if day not in cases and old:
                    cases[day].append(_finding(old, latest["review_sha256"]))
                cases[day].append(_finding(row, receipt["review_sha256"]))
        latest = receipt
    if latest is None:
        raise ValueError("Supply an action review ID")
    active = latest["open_dates"]
    resolved = sorted(day for day, row in latest["observations"].items() if row["status"] == "RESOLVED")
    current = {day: cases[day][-1] for day in active}
    # Flagged dates first. Never represent unquantifiable cases as zero-impact.
    queue = sorted(active, key=lambda day: (not current[day]["reasons"], day))
    checks = latest["independent_events"]
    return dict(schema=1, purpose="action_resolution_only", research_authorized=False,
                symbol=latest["symbol"], input_kind=latest["input_kind"], feeds=latest["feeds"],
                evidence_source=latest["evidence_source"], start=latest["start"], through=latest["through"],
                status=latest["status"], review_sha256=review_id, reviews=chain,
                source_warnings=latest["source_warnings"], independent_status=checks["status"],
                independent_issues=checks["issues"],
                other_flags=[flag for flag in checks["flags"] if flag["date"] not in latest["observations"]],
                outstanding=queue, resolved=resolved, cases=dict(cases), revisions=revisions,
                open_by_reason=dict(Counter(reason for entry in current.values() for reason in entry["reasons"])),
                open_by_status=dict(Counter(entry["status"] for entry in current.values())),
                open_by_fit=dict(Counter(entry["impact"]["classification"] for entry in current.values()
                                         if entry["impact"])),
                unmeasured_dates=[day for day in queue if not current[day]["impact"]])


def markdown(report):
    lines = [f'# {report["symbol"]} action investigations · {report["status"]}', "",
             f'{report["start"]} to {report["through"]} · {len(report["reviews"])} reviews · '
             f'{len(report["outstanding"])} outstanding · {len(report["resolved"])} resolved',
             "", f'Review `{report["review_sha256"]}` · independent checks {report["independent_status"]}',
             "", "Diagnostic only. No research authorization. Gaps compare adjusted growth with the independent "
             "cash and split scenario. Cash differences are reported minus independent USD per new share. "
             "Missing impact is unknown. Conditional rows assume no simultaneous split.", ""]
    for issue in report["source_warnings"] + report["independent_issues"]:
        lines.append(f"- {issue}")
    for flag in report["other_flags"]:
        lines.append(f'- {flag["date"]} · {flag["reason"]}')
    if report["revisions"]:
        lines.extend(["", "## Revised amounts and split ratios", "",
                      "Each effect reprices the independent terms at the newer raw closes. "
                      "Check the source vintages even when both feeds now agree.", ""])
        for revision in report["revisions"]:
            fields = ", ".join(f"{name.replace('_', ' ')} {v['before']} → {v['after']}"
                               for name, v in revision["changes"].items())
            effect = revision["independent_terms_effect_bp"]
            amount = "unavailable" if effect is None else f"{effect} bp"
            lines.append(f"- {revision['date']} · {revision['previous_review'][:12]} → "
                         f"{revision['review'][:12]} · {fields} · effect {amount}")
    for title, dates in (("Outstanding", report["outstanding"]), ("Resolved", report["resolved"])):
        if not dates:
            continue
        lines.extend(["", f"## {title}", "",
                      "| Date | Status | Flags | Cash comparison | Cash difference ($) | Adjustment fit | Gap (bp) | Next steps |",
                      "|---|---|---|---|---:|---|---:|---|"])
        for day in dates:
            row = report["cases"][day][-1]
            impact = row["impact"] or {}
            fit = impact.get("classification", "unavailable")
            if impact.get("assumption"):
                fit += " (conditional)"
            lines.append(f'| {day} | {row["status"]} | {", ".join(row["reasons"]) or "—"} | '
                         f'{row["cash"]["classification"]} | {row["cash"]["difference_usd"] or "—"} | '
                         f'{fit} | {impact.get("adjusted_minus_economic_bp", "—")} | '
                         f'{" ".join(row["next_steps"]) or "—"} |')
    return "\n".join(lines).rstrip() + "\n"


def arguments(commands):
    parser = commands.add_parser("action-resolution", help="Track dated investigations and quantify adjustment gaps")
    parser.add_argument("review_id")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")


def run(args, home):
    report = resolve(home, args.review_id)
    print(markdown(report) if args.format == "markdown" else json_bytes(report).decode(), end="")
