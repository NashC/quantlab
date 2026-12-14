"""Produce or check a private, read-only decision brief for the Treasury study."""

import argparse
import csv
import os
from datetime import date
from pathlib import Path

from quantlab import etf_qualification, readiness, study_registration
from quantlab.action_evidence import audit_evidence
from quantlab.calendar import NEW_YORK
from quantlab.codec import digest, json_bytes
from quantlab.delivery import delivery_checks, review_findings
from quantlab.history_sources import _json, _read
from quantlab.pilot_reconciliation import reconcile, valid_date
from quantlab.price_episodes import investigate


def _support(screen, sources):
    """Partition the supplied split evidence by publisher, not receipt count."""
    counts = dict(issuer_only=0, vendor_only=0, both=0,
                  unsupported=sum(g["sessions"] for g in screen["unverified"]))
    groups = {frozenset(["issuer"]): "issuer_only", frozenset(["EODHD"]): "vendor_only",
              frozenset(["issuer", "EODHD"]): "both"}
    for span in [*screen["split_events"], *screen["no_split_ranges"]]:
        group = groups.get(frozenset(sources[key] for key in span["records"]))
        if not group:
            raise ValueError("Unknown split witness")
        counts[group] += span.get("sessions", 1)
    if sum(counts.values()) != screen["expected_sessions"]:
        raise ValueError("Split support does not cover the requested calendar")
    return counts


def _decision(study, review, splits, individual=None):
    if (study["pins"].get("snapshot") != review["marilux_snapshot"]
            or study["pins"].get("evidence") != review["issuer_sha256"]
            or study["cutoff"] != review["observed_through"]
            or review["issuer_sha256"] not in splits["sources"]):
        raise ValueError("Study inputs or issuer evidence changed during review")
    findings = list(review["blockers"])
    if individual:
        findings.extend(f"{s} has open individual ETF checks." for s, f in individual["funds"].items()
                        if f["status"] != "PASS")
    if review["action_status"] != "CHECKED":
        findings.append("Review original cash amounts, payment dates and independent split coverage.")
    for symbol, fund in review["funds"].items():
        if not fund["staged_cash_file"]:
            findings.append(f"{symbol} needs the original Marilux dividend CSV for three-source review.")
        elif fund["distributions"]["exceptions"]:
            findings.append(f"{symbol} has unmatched distribution terms across the three sources.")
        raw = fund["staged_raw"]
        if raw and (raw["invalid"] or any(raw[k]["status"] != "AGREE" for k in ("eodhd", "paired"))):
            findings.append(f"{symbol} needs a separate check of the staged raw prices.")
        extra = splits["funds"][symbol]
        for kind in ("splits", "dividends"):
            if extra[kind]["conflicts"]:
                findings.append(f"{symbol} has conflicting {kind} across the supplied records.")
        if extra["splits"]["unverified"]:
            findings.append(f"{symbol} lacks split evidence through the requested capture cutoff.")
    if study["checks"]["qualification"] != "Passed":
        status = "BLOCKED"
    elif findings:
        status = "REVIEW"
    elif study["checks"]["approval"] != "Verified":
        status = "AWAITING_APPROVAL"
    elif study["checks"]["registration"] != "Verified":
        status = "AWAITING_REGISTRATION"
    elif study["status"] == "Ready":
        status = "READY"
    else:
        raise ValueError("Inconsistent study checks")
    capture = all(f["paired"]["timestamped"] and f["paired"]["capture_complete"]
                  for f in review["funds"].values())
    if not capture:
        action = "Obtain one reviewed SPY, IEF and BIL capture with both ZIP times and complete session coverage."
    elif status == "REVIEW":
        action = findings[0]
    else:
        action = study["action"]
    return dict(status=status, next_step=action, diagnostic_findings=findings)


def _delivery(path):
    raw = _read(path)
    report = _json(raw)
    when, live, _ = delivery_checks(report)
    result = dict(sha256=digest(raw), as_of=when.astimezone(NEW_YORK).isoformat(), live=live,
                  snapshot=report["snapshot"], manifest=report["manifest"],
                  launch=report["launch_sessions"], launch_compared=report["launch_comparison_verified"],
                  status=report["commissioning"]["status"], waiting=report["commissioning"]["waiting_for"],
                  problems=report["commissioning"]["problems"])
    findings = review_findings(report)
    if findings:
        result["reviews"] = findings
    return result


def _prices(home, review, audit, diagnostics, quotes, additional, gld_workbook):
    if audit is None and not diagnostics and not quotes and not additional and not gld_workbook:
        return None
    if not audit or not diagnostics:
        raise ValueError("Supply the historical audit and matching price diagnostics together")
    raw = _read(audit)
    report = _json(raw)
    episodes = investigate(audit, diagnostics, quotes, additional, archive=home, gld_workbook=gld_workbook)
    if (report["pilot_sha256"] != review["pilot_sha256"] or episodes["audit_sha256"] != digest(raw)
            or report["inventory"] not in (None, review["inventory"])
            or any(report[key] != review[key] for key in ("start", "through", "marilux_snapshot", "issuer_sha256"))
            or any(report["funds"][s]["snapshot"] != review["eodhd_snapshot"] for s in review["funds"])):
        raise ValueError("Price investigation does not match the selected pilot")
    return dict(sha256=digest(json_bytes(episodes)), audit_sha256=digest(raw),
                summary=episodes["summary"], funds=episodes["funds"], incomplete=episodes["incomplete_funds"])


def build(home, *, extra_events=(), release=None, registration=None, operations=None,
          audit=None, diagnostics=(), quotes=None, additional=None, gld_workbook=None, **inputs):
    rules = study_registration.protocol()
    start, through = (date.fromisoformat(rules[k]) for k in ("first_session", "last_session"))
    issuer = inputs["issuer"]
    choice = {} if release is not None or registration is not None else {"snapshot": inputs["marilux_snapshot"]}
    study = readiness.assess_treasury(home, events=issuer, release=release, registration=registration, **choice)
    review = reconcile(home, start=start, through=through, **inputs)
    splits = audit_evidence([issuer, *extra_events], start=start, through=through,
                            split_through=inputs["capture_through"], symbols=rules["symbols"])
    # A raw staged file cannot supply a missing paired capture.
    present = [s for s in rules["symbols"] if review["funds"][s]["paired"]["closes"]]
    checks = None
    if present:
        key = review["marilux_snapshot"]
        individual = etf_qualification.assess(home, [key], start=start, through=through, symbols=present,
                                              evidence=issuer, references=[review["eodhd_snapshot"]])
        if individual["captures"][key]["evidence_sha256"] != review["issuer_sha256"]:
            raise ValueError("Evidence changed during individual checks")
        checks = dict(sha256=digest(json_bytes(individual)),
                      funds={s: {k: f[k] for k in ("status", "blockers", "corrections")}
                             for s, f in individual["funds"].items()})
    decision = _decision(study, review, splits, checks)
    return dict(schema=2, purpose="treasury_evidence_review", research_authorized=False,
                protocol_sha256=digest(json_bytes(rules)), study=study, decision=decision,
                reconciliation=review, split_screen_sha256=digest(json_bytes(splits)),
                split_sources=splits["sources"],
                split_support={s: _support(row["splits"], splits["sources"]) for s, row in splits["funds"].items()},
                cash_conflicts={s: row["dividends"]["conflicts"] for s, row in splits["funds"].items()},
                split_screen={s: row["splits"] for s, row in splits["funds"].items()},
                operations=_delivery(operations) if operations else None,
                individual=checks, prices=_prices(home, review, audit, diagnostics, quotes, additional, gld_workbook))


def brief(result):
    study, review, decision = (result[k] for k in ("study", "reconciliation", "decision"))
    checks = study["checks"]
    lines = [
        "# Treasury substitution study",
        "", f"**{decision['status'].replace('_', ' ')}** · {study['first']} through {study['last']}",
        "", decision["next_step"], "",
        f"Qualification **{checks['qualification']}** · Owner approval **{checks['approval']}** · "
        f"Registration **{checks['registration']}**",
        "", "This review leaves approval and registration unchanged. No portfolio was scored.",
        "", "## Paired market prices", "",
        f"Requested cutoff {review['capture_through']}. Observed cutoff {review['observed_through']}. "
        f"The study requires {review['expected_sessions']:,} closes per fund.", "",
        "| ETF | Both ZIP times | Paired closes | Adjusted returns | Raw close differences | Daily flags | Drift flags |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    funds = review["funds"]
    for s, row in funds.items():
        p = row["paired"]
        raw = f"{p['close_differences']:,}" if p["closes"] else "—"
        flags = f"{p['daily_flags']} | {p['drift_flags']}" if p["returns"] else "— | —"
        lines.append(f"| {s} | {'Yes' if p['timestamped'] else 'Missing'} | {p['closes']:,} | "
                     f"{p['returns']:,} | {raw} | {flags} |")
    lines.extend(["", "Daily flags measure adjusted return differences over 1 bp. Drift uses relative growth "
                  "since the start of each continuous comparison. A dash means no overlapping observations.", ""])
    individual = (result["individual"] or {}).get("funds", {})
    for s in funds:
        assessment = individual.get(s)
        status = assessment["status"].lower() if assessment else "no paired comparison"
        lines.append(f"- {s} individual review · {status}")
    for s, row in funds.items():
        raw = row["staged_raw"]
        if raw:
            side = raw["eodhd"]
            lines.append(f"- {s} has {side['differences']:,} exact close differences across "
                         f"{side['compared']:,} staged comparisons with EODHD. "
                         f"{len(side['over_half_cent']):,} exceed half a cent and {len(side['over_one_bp']):,} exceed 1 bp "
                         "of the staged close.")
    if result["prices"]:
        summary = result["prices"]["summary"]
        lines.extend(["", "## Raw price returns", "",
                      f"The wider review grouped {summary['intervals']:,} daily price-return gaps over 1 bp into "
                      f"{summary['episodes']:,} episodes. {summary['cancels']:,} canceled exactly and "
                      f"{summary['residual_over_one_bp']:,} ended more than 1 bp apart. "
                      f"{summary['observed']:,} of {summary['material']:,} material closes had supplemental "
                      "observations. Public quotes require source review."])
        if result["prices"]["incomplete"]:
            lines.append("Incomplete or absent references for " + ", ".join(result["prices"]["incomplete"]) + ".")
        lines.extend(["", "| ETF | Reference for EODHD | Compared intervals | Episodes | Ended over 1 bp apart | Material closes with quotes |",
                      "|---|---|---:|---:|---:|---:|"])
        for s in funds:
            f = result["prices"]["funds"][s]
            if f is None or not f["compared"]:
                lines.append(f"| {s} | — | — | — | — | — |")
            else:
                coverage = f"{f['observed']} of {f['material']}" if f['material'] else "—"
                lines.append(f"| {s} | {f['reference']} | {f['compared']:,} of {f['expected']:,} | {f['episodes']} | "
                             f"{f['residual_over_one_bp']} | {coverage} |")
    lines.extend(["", "## Original cash per share", "",
                  "| ETF | Ex-dates | All agree | Issuer + Marilux only | Issuer + EODHD only | Both vendors only | All differ | Missing |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for s, row in funds.items():
        events = row["distributions"]
        if not row["staged_cash_file"]:
            lines.append(f"| {s} | {events['ex_dates']} | — | — | — | — | — | No file |")
            continue
        counts = [events["cash"].get(k, 0) for k in
                  ("all", "issuer_marilux", "issuer_eodhd", "eodhd_marilux", "all_different", "missing")]
        lines.append(f"| {s} | {events['ex_dates']} | " + " | ".join(map(str, counts)) + " |")
    lines.extend(["", "The three records may share upstream sources. Agreement alone cannot settle a discrepancy.",
                  "", "### Payment dates and missing distributions", ""])
    issues = []
    for s, row in funds.items():
        if not row["staged_cash_file"]:
            issues.append(f"- {s} has no staged dividend file. Three-source comparison unavailable.")
        for day, event in row["distributions"]["exceptions"].items():
            if event["amount"] == "unavailable" and day not in row["payment_issues"]:
                continue
            if event["payment"] == "all" and event["amount"] != "missing":
                continue
            terms = []
            for label in ("issuer", "eodhd", "marilux"):
                value = event["sources"][label]
                if not value:
                    terms.append("no file" if label == "marilux" and not row["staged_cash_file"] else "no row")
                else:
                    paid = value["paid"]
                    terms.append(paid if valid_date(paid) else "unknown" if paid is None else "invalid date")
            issues.append(f"- **{s} · {day}** — Payable dates in issuer, EODHD and Marilux order are "
                          + ", ".join(terms) + ".")
            timing = event.get("timing_scenario")
            if timing and timing["versus_ex_bp"] is not None:
                delta = timing["versus_issuer_bp"]
                detail = (f"The change versus the issuer date is {float(delta):+.6f} bp." if delta is not None
                          else "The issuer date cannot serve as a valid comparison.")
                issues.append(f"  Reinvesting on {timing['vendor_date']} changes fractional shares by "
                              f"{float(timing['versus_ex_bp']):+.6f} bp versus the ex-date. " + detail)
            scenario = event.get("omission_scenario")
            if scenario and scenario["eodhd"]:
                effect = scenario["eodhd"]["issuer_cash_effect_bp"]
                residual = scenario["eodhd"]["adjusted_minus_with_cash_bp"]
                issues.append(f"  Including issuer cash changes the modeled daily return by {float(effect):.2f} bp "
                              f"using EODHD closes and share terms. EODHD’s adjusted return differs from the "
                              f"with-cash estimate by {float(residual):+.3f} bp. Marilux’s cash file alone "
                              "cannot establish the treatment in its adjusted prices.")
                if "staged" in scenario:
                    staged = scenario["staged"]
                    issues.append(f"  EODHD minus staged Marilux is {float(staged['raw_gap_bp']):+.2f} bp "
                                  "on price alone. Adding issuer cash only to the EODHD side gives "
                                  f"{float(staged['with_cash_minus_staged_price_bp']):+.2f} bp.")
                if scenario["paired"]:
                    paired = scenario["paired"]
                    issues.append(f"  The paired adjusted return differs from the with-cash calculation by "
                                  f"{paired['adjusted_minus_with_cash_bp']} bp and the without-cash calculation "
                                  f"by {paired['adjusted_minus_without_cash_bp']} bp.")
    lines.extend(issues or ["No unmatched payment dates in the observed records."])
    if any("timing_scenario" in event for row in funds.values()
           for event in row["distributions"]["exceptions"].values()):
        lines.extend(["", "Timing estimates use one distribution, issuer cash and EODHD closes. "
                      "They assume fractional shares, unchanged share units and no fees, interest or taxes. "
                      "They cannot establish the actual payment date."])
    lines.extend(["", "## Split coverage", "",
                  f"Each session after entry through {review['capture_through']} counts once per ETF. "
                  "Multiple receipts from the same publisher count as one source.", "",
                  "| ETF | Issuer only | EODHD only | Both | Unsupported |",
                  "|---|---:|---:|---:|---:|"])
    for s, counts in result["split_support"].items():
        columns = [counts[k] for k in ("issuer_only", "vendor_only", "both", "unsupported")]
        lines.append(f"| {s} | " + " | ".join(f"{n:,}" for n in columns) + " |")
    lines.extend(["", "EODHD can check Marilux but cannot independently validate itself. "
                  "Combined coverage cannot replace a single qualified release.",
                  "", "## Follow-up", ""])
    tasks = [task for fund in study["funds"].values() for task in fund["actions"]]
    if review["action_summary"]["payment_conflicts"]:
        tasks.append("Seek original distribution notices for the disputed payment dates.")
    if review["action_summary"]["amount_differences"]:
        tasks.append("Separate differences in reporting precision from omitted distributions.")
    tasks.extend(review["review_notes"])
    lines.extend([f"- {task}" for task in dict.fromkeys(tasks)] or [decision["next_step"]])
    findings = decision["diagnostic_findings"]
    if findings:
        lines.extend(["", f"See `decision.diagnostic_findings` in evidence.json for all {len(findings)} "
                      "open findings, including source warnings and per-fund checks."])
    ops = result["operations"]
    if ops:
        scope = "Pi export and local restore" if ops["live"] else "Local restore only"
        lines.extend(["", "## Daily operations", "", f"{scope} · {ops['as_of']} · **{ops['status']}**",
                      "", "This dated observation is separate from historical eligibility."])
        lines.extend("- " + name.replace("_", " ").capitalize() for name in ops["problems"] + ops["waiting"])
        lines.extend("- " + note for note in ops.get("reviews", []))
        if ops["launch"]:
            for point in ops["launch"]:
                count = point["compared_changes"]
                changes = "no complete comparison" if count is None else f"{count:,} revised fields"
                supplement = point["supplement"].replace("_", " ")
                label = point["symbol"] or "actions"
                lines.append(f"- {point['session']} · prices {point['primary']} · {label} {supplement} · {changes}")
    lines.extend(["", "## Replay", "", f"Evidence report SHA-256 `{digest(json_bytes(result))}`",
                  "", "Keep the accompanying evidence.json with this brief. Recheck both against the original inputs."])
    return "\n".join(lines) + "\n"


def publish(result, path, *, verify=False):
    files = {"evidence.json": json_bytes(result), "decision.md": brief(result).encode()}
    if verify:
        if path.is_symlink() or not path.is_dir() or {p.name for p in path.iterdir()} != files.keys():
            raise ValueError("Expected the original two-file report directory")
        if any(_read(path / name) != data for name, data in files.items()):
            raise ValueError("Report differs from replay")
    else:
        path.mkdir(mode=0o700)
        for name, data in files.items():
            with (path / name).open("xb") as output:
                output.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    for field in ("batch", "eodhd-snapshot", "marilux-snapshot", "inventory"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--issuer", required=True, type=Path)
    parser.add_argument("--capture-through", required=True, type=date.fromisoformat)
    parser.add_argument("--extra-events", action="append", type=Path, default=[])
    parser.add_argument("--diagnostics", action="append", type=Path, default=[])
    for field in ("audit", "quotes", "additional", "operations", "gld-workbook"):
        parser.add_argument("--" + field, type=Path)
    pin = parser.add_mutually_exclusive_group()
    pin.add_argument("--release")
    pin.add_argument("--registration")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = vars(parser.parse_args())
    out, verify = args.pop("out"), args.pop("verify")
    path = verify or out
    try:
        parent = path.parent.resolve(strict=True)
        if not verify and (parent.is_relative_to(args["home"].resolve())
                           or any((p / ".git").exists() for p in (parent, *parent.parents))):
            raise ValueError("Choose a new private directory outside the archive and Git")
        result = build(**args)
        publish(result, path, verify=bool(verify))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, csv.Error) as exc:
        parser.exit(1, f"Could not complete evidence review · {exc}\n")
    status = result["decision"]["status"]
    print(f"{'Replayed' if verify else 'Wrote'} {status} · {path / 'decision.md'}")
    if status != "READY":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
