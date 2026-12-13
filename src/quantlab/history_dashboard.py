"""Offline, read-only view of one historical qualification report."""

from datetime import date
from html import escape
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.history_coverage import STARTS


def _text(value):
    return escape(str(value)) if value is not None else "Unavailable"


def _label(value):
    return _text(value).replace("_", " ")


def _span(first, last):
    return _text(first) if first == last else f"{_text(first)} – {_text(last)}"


def _list(items):
    rows = "".join(f"<li>{_text(item)}</li>" for item in items)
    return f"<ul>{rows}</ul>" if rows else ""


def _badge(status):
    label = {"PASS": "Pass", "BLOCKED": "Blocked", "UNVERIFIED": "Unverified", "REVIEW": "Review",
             "ABSENT": "Absent"}[status]
    return f'<span class="state {status.lower()}">{label}</span>'


def _count(count, label):
    return f"{count:,} {label}{'' if count == 1 else 's'}"


def _gaps(gaps):
    if not gaps:
        return "<p>No missing sessions.</p>"
    return _list(f"{g['kind'].capitalize()} gap · {g['first']} – {g['last']} · "
                 f"{_count(g['sessions'], 'session')}" for g in gaps)


def _timeline(index, gaps):
    # Share the same trading-session scale across all funds. A stroke keeps
    # single-day gaps visible at phone sizes. Exact counts are printed separately.
    spans = []
    for gap in gaps:
        start, end = index[gap["first"]], index[gap["last"]]
        if end - start + 1 != gap["sessions"]:
            raise ValueError("Inconsistent historical gap")
        spans.append(f'<rect x="{start}" width="{end - start + 1}" height="10"/>')
    return (f'<svg class="track" viewBox="0 0 {len(index)} 10" preserveAspectRatio="none" '
            f'aria-hidden="true">{"".join(spans)}</svg>')


def _findings(flags, diagnostics=None):
    rows = []
    for flag in flags:
        day = flag["date"]
        reason = _label(flag["reason"])
        facts = []
        if flag.get("fields"):
            facts.append("Affected fields · " + ", ".join(_text(field) for field in flag["fields"]))
        for key, label in (("gap_bp", "Gap"), ("return_bp", "Move")):
            if key in flag:
                facts.append(f"{label} {_text(flag[key])} bp")
        for key in ("reported", "independent"):
            if key in flag:
                facts.append(f"{key.title()} {_text(flag[key])}")
        diagnostic = flag.get("diagnostic") or (diagnostics or {}).get(day)
        if diagnostic:
            facts.append(_label(diagnostic))
        rows.append(f"<li><time>{_text(day)}</time><span>{reason}</span><span>{' · '.join(facts)}</span></li>")
    if not rows:
        return ""
    findings = f'<ul class="findings">{"".join(rows)}</ul>'
    if len(rows) <= 8:
        return findings
    return f'<details><summary>Inspect all {len(rows):,} dated findings</summary>{findings}</details>'


def _checks(checks, diagnostics=None):
    if not checks:
        return "<p>Missing price history.</p>"
    line = _badge(checks["status"])
    if checks["status"] != "UNVERIFIED" and "overlap_returns_checked" not in checks:
        line += f" · {_count(checks['returns_checked'], 'return')} checked"
        # An incomplete ledger may expose mismatches while another action type is missing.
        if not checks.get("issues"):
            line += f" · {_count(checks['dividends'], 'cash date')} · {_count(checks['splits'], 'split')}"
    if "overlap_returns_checked" in checks:
        window = _span(checks["overlap_first"], checks["overlap_through"])
        line += f" · Partial overlap · {_count(checks['overlap_returns_checked'], 'return')} checked · {window}"
    if "reason" in checks:
        line += " · " + _text(checks["reason"])
    intervals = [f"{kind.title()} evidence · {data['first']} – {data['through']}"
                 + (f" · {_count(data['rows'], 'row')}" if "rows" in data else "")
                 for kind, data in checks.get("evidence", {}).items()]
    return (f"<p>{line}</p>" + _list(intervals) + _list(checks.get("issues", []))
            + _findings(checks.get("flags", []), diagnostics))


def _source_checks(fund):
    evidence = fund.get("evidence", {})
    issues = [f"Flagged response · {name}" for name in evidence.get("flagged_responses", [])]
    if evidence.get("receipt_review"):
        issues.append("Provider receipt requires review")
    for gap in evidence.get("gaps", []):
        issues.append(f"{gap['start']} – {gap['end']} · {gap['days']} calendar days between issuer "
                      f"observations or window edges, above the {evidence['gap_limit_days']}-day limit")
    return _checks(fund["validation"], fund.get("cash_diagnostics")) + _list(issues)


def _history(span, *, staged=False):
    dates = _span(span["observed_first"], span["observed_last"])
    exceptions = [f"{day} · {count} rows · {kind}" for kind in ("duplicates", "unexpected")
                  for day, count in span[kind].items()]
    return f"""<p>{span['observed_sessions']:,} of {span['expected_sessions']:,} {"dates present" if staged else "closes"}
    since {_text(span['expected_first'])}. Observed range · {dates}</p>
    {_gaps(span['gaps'])}{_list(exceptions)}"""


def _extent(ledger, first_return, last):
    """Describe the date range only. A complete span can still fail reconciliation."""
    if first_return is None:
        return "N/A"
    if not ledger:
        return "Missing"
    if ledger["through"] < first_return or ledger["first"] > last:
        return "Outside"
    if ledger["first"] <= first_return and ledger["through"] >= last:
        return "Full"
    return "Partial"


def _next_step(check, actions, closes, cash, splits, panel):
    if not panel["expected_returns"]:
        return "Extend the window"
    if not closes:
        return "Obtain price history"
    if closes < panel["expected_sessions"]:
        return "Resolve missing closes"
    if "Actual retrieval time unknown" in check["blockers"]:
        return "Confirm retrieval time or recapture"
    if check["price_flags"]:
        return "Reconcile paired prices"
    if actions["flags"]:
        return "Investigate action discrepancies"
    if cash != "Full" or splits != "Full":
        missing = [name for name, span in (("cash", cash), ("split", splits)) if span != "Full"]
        return "Obtain " + " and ".join(missing) + " records"
    if actions["status"] != "PASS" or actions["returns_checked"] != panel["expected_returns"]:
        return "Reconcile actions and returns"
    if check["volume"]["status"] != "PASS":
        return "Verify share units"
    if check["blockers"]:
        return "Review fund blockers"
    return "Fund checks passed"


def _progress(report, index):
    panel = report["panel"]
    first_return = next((day for day, i in index.items() if i == 1), None)
    rows = []
    for symbol in STARTS:
        check = report["funds"][symbol]
        events = report["independent_events"]["funds"][symbol]
        closes = len(index) - sum(g["sessions"] for g in panel["gaps_by_symbol"][symbol])
        checked = events.get("overlap_returns_checked", events["returns_checked"])
        cash, splits = (_extent(events["evidence"].get(k), first_return, report["through"])
                        for k in ("dividends", "splits"))
        volume = check["volume"]
        if check["status"] == "PASS" and (
                not panel["expected_returns"] or closes != len(index) or check["price_flags"]
                or volume["status"] != "PASS" or volume["flags"] or volume["sessions_checked"] != len(index)
                or events["status"] != "PASS" or events["flags"] or events["issues"]
                or not events["splits_verified"] or cash != "Full" or splits != "Full"
                or "overlap_returns_checked" in events or checked != panel["expected_returns"]):
            raise ValueError(f"{symbol} qualification contradicts underlying checks")
        step = _next_step(check, events, closes, cash, splits, panel)
        cells = [("Closes", f"{closes:,}"), ("Cash", cash), ("Splits", splits),
                 ("Returns checked", f"{checked:,}"), ("Volume", _badge(check["volume"]["status"]))]
        body = "".join(f'<td><span class="mobile">{label}</span>{value}</td>' for label, value in cells)
        rows.append(f"""<tr id="progress-{symbol}">
          <th scope="row"><a href="#checks-{symbol}">{symbol}</a></th>{body}
          <td class="step"><span class="mobile">Next step </span>{step}</td>
          <td>{_badge(check["status"])}</td></tr>""")
    return f"""<section class="progress" aria-labelledby="progress">
      <div class="heading"><h2 id="progress">Qualification by ETF</h2>
        <strong>{report['funds_passing']} of {len(STARTS)} funds passed</strong></div>
      <p>Select an ETF for all blockers. Full means independent records span the return window.
      Of {panel['expected_returns']:,} possible returns per fund, the checked count includes flagged results.</p>
      <table aria-labelledby="progress">
        <thead><tr><th>ETF</th><th>Closes</th><th>Cash</th><th>Splits</th><th>Returns checked</th>
          <th>Volume</th><th>Next step</th><th>Fund</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table></section>"""


def _fund(report, symbol, index):
    fund = report["current_assessment"]["funds"][symbol]
    checked = report["funds"][symbol]
    independent = report["independent_events"]["funds"][symbol]
    volume = checked["volume"]
    gaps = report["panel"]["gaps_by_symbol"][symbol]
    missing = sum(g["sessions"] for g in gaps)
    observed = len(index) - missing
    source = fund["validation"]
    internal = _badge(source["status"] if source else "ABSENT")
    return f"""<details class="fund" id="{symbol}">
    <summary class="grid">
      <b>{symbol}</b>
      <span class="coverage">{_timeline(index, gaps)}<span>{_count(observed, 'close')}</span></span>
      <span class="missing">{missing:,} <span class="mobile">missing</span></span>
      <span><span class="mobile">Source returns </span>{internal}</span>
      <span><span class="mobile">Independent actions </span>{_badge(independent['status'])}</span>
      <span class="result"><span class="mobile">Qualification </span>{_badge(checked['status'])}</span>
    </summary>
    <div class="detail">
      <div class="heading"><h3 id="checks-{symbol}" tabindex="-1">{symbol} · Qualification</h3>
      <a href="#progress-{symbol}">Back to {symbol}</a></div>{_list(checked['blockers']) or '<p>No fund blockers.</p>'}
      {_findings(checked.get('price_flags', []))}
      <div class="pair"><div><h4>Shared window</h4>{_gaps(gaps)}</div>
      <div><h4>Full history</h4>{_history(fund["coverage"])}</div></div>
      <h4>Source returns · full history</h4>
      <p>Action source · {_text(fund['actions'])}</p>{_source_checks(fund)}
      <h4>Independent dividends and splits</h4>{_checks(independent)}
      <h4>Volume</h4><p>{_badge(volume['status'])} · {_label(volume['basis'])}
      · {_count(volume['sessions_checked'], 'session')} checked</p>{_findings(volume['flags'])}
    </div></details>"""


def _staged_prices(span):
    if not span:
        return "Missing"
    bounded = ""
    if "window_sessions" in span:
        bounded = (f"<p>Shared window · {span['window_usable']:,} of {span['window_sessions']:,} usable"
                   f" · {span['window_missing']:,} missing · {span['window_invalid']:,} invalid</p>")
    invalid = _list(f"Invalid bar · {day}" for day in span.get("invalid_bars", []))
    return bounded + invalid + _history(span, staged=True)


def _dividends(div):
    if not div:
        return "Missing"
    result = f"{_count(div['rows'], 'row')}<p>{_span(div['first'], div['last'])}</p>"
    if "flags" not in div:
        return result + "<p>No independent comparison.</p>"
    if "compared_first" in div:
        dates = _span(div["compared_first"], div["compared_through"])
        result += f"<p>{_label(div['source'])} comparison · {dates}</p>"
    if div.get("requires_review"):
        result += '<p class="warning">Independent evidence requires review.</p>'
    if "provisional_matches" in div:
        result += f"<p>Provisional matches · {div['provisional_matches']:,}</p>"
    if "compared" in div:
        if div["compared"]:
            result += (f"<p>{div['matched']:,} of {_count(div['compared'], 'cash date')} matched exactly."
                       f" Missing from provider · {div['missing_provider']:,}."
                       f" Missing from independent record · {div['missing_independent']:,}."
                       f" Different amounts · {div['different_amount']:,}.</p>")
        else:
            result += "<p>No cash dates to compare. Payment history remains unconfirmed.</p>"
    return result + _findings(div["flags"])


def _paired_prices(fund):
    pair = fund["window_pairs"]
    line = (f"Usable raw and adjusted closes · {pair['sessions']:,} of {pair['expected_sessions']:,}"
            f" · Adjacent return intervals · {pair['adjacent_returns']:,} of {pair['expected_returns']:,}")
    if pair["first_unpaired"]:
        line += " · First unpaired session · " + _text(pair["first_unpaired"])
    return f'<p class="paired">{line}</p>'


def _inventory(inventory):
    if not inventory:
        return ""
    rows, issues = [], []
    counts = {"raw": 0, "adj": 0, "dividends": 0}
    compared = differences = missing = matched = provisional = 0
    for symbol in STARTS:
        fund = inventory["funds"][symbol]
        for key in counts:
            counts[key] += fund[key] is not None
        labels = []
        for kind, label in (("raw", "Raw"), ("adj", "Adjusted")):
            span = fund[kind]
            if span:
                labels.append(label)
                for day in span.get("invalid_bars", []):
                    issues.append(f"{symbol} · {day} · invalid {kind} bar")
        div = fund["dividends"]
        if div:
            labels.append("Dividends")
            if "flags" in div:
                discrepancies = div["different_amount"] + div["missing_provider"] + div["missing_independent"]
                if (div["compared"] != div["matched"] + len(div["flags"])
                        or len(div["flags"]) != discrepancies):
                    raise ValueError("Inconsistent staged cash totals")
                compared += int(div["compared"] > 0)
                matched += div["matched"]
                if div.get("requires_review"):
                    pending = div.get("provisional_matches", div["matched"])
                    if type(pending) is not int or not 0 <= pending <= div["matched"]:
                        raise ValueError("Inconsistent provisional cash totals")
                    provisional += pending
                elif div.get("provisional_matches"):
                    raise ValueError("Provisional matches require a review flag")
                for flag in div["flags"]:
                    if flag["reason"].startswith("missing_"):
                        missing += 1
                        issues.append(f"{symbol} · {flag['date']} · {flag['reason'].replace('_', ' ')}")
                    else:
                        differences += 1
                if div["flags"]:
                    labels.append(_count(len(div["flags"]), "cash flag"))
                if div.get("requires_review"):
                    labels.append("Evidence under review")
        rows.append(f"""<details class="staged" id="staged-{symbol}">
        <summary><strong>{symbol}</strong> · {" · ".join(labels) or "No files"}</summary>
        {_paired_prices(fund)}
        <div class="delivery">
          <div><b>Raw</b>{_staged_prices(fund['raw'])}</div>
          <div><b>Adjusted</b>{_staged_prices(fund['adj'])}</div>
          <div><b>Dividends</b>{_dividends(div)}</div>
        </div></details>""")
    match_summary = ""
    summary = (f"{_count(counts['raw'], 'raw export')} · {_count(counts['adj'], 'adjusted export')} · "
               f"{_count(counts['dividends'], 'dividend file')}")
    if compared:
        summary += (f" · {_count(compared, 'fund')} compared · {_count(differences, 'amount difference')}"
                    f" · {_count(missing, 'unmatched cash date')}")
        total = matched + differences + missing
        match_summary = (f'<p class="matches"><b>Cash dates matched</b> · {matched:,} of {total:,}'
                         f' · Provisional matches included · {provisional:,}</p>')
    groups = {}
    for symbol, files in inventory["funds"].items():
        price_files = (bool(files["raw"]), bool(files["adj"]))
        label = {(True, True): "Both price files", (True, False): "Raw only",
                 (False, True): "Adjusted only", (False, False): "No price files"}[price_files]
        groups.setdefault(label, []).append(symbol)
    prices = "".join(f'<p><b>{label}</b> · {", ".join(sorted(symbols))}</p>'
                     for label, symbols in sorted(groups.items()))
    paired = sum(f["window_pairs"]["sessions"] == f["window_pairs"]["expected_sessions"]
                 for f in inventory["funds"].values())
    return f"""<section class="inventory"><div class="staging">
      <div class="heading"><h2>Staged prices</h2><strong>{paired} of {len(STARTS)} complete pairs</strong></div>
      <p>Separate delivery · excluded from qualification. Complete pairs require usable raw and adjusted bars
      on every shared session. File counts below describe this delivery only.</p>{prices}{match_summary}</div><details>
      <summary>Separate Marilux downloads · {_count(len(inventory['files']), 'file')}</summary>
      <p><b>{summary}</b></p>{_list(issues)}
      <p>Staging only through {_text(inventory['through'])}. These files have no effect on snapshot coverage
      or qualification. Full-history counts include invalid bars. Cash amounts are USD per share.
      Open a fund to review the supplied files.</p>{"".join(rows)}
    </details></section>"""


def _audit(report):
    assessment = report["current_assessment"]
    events = report["independent_events"]
    items = [
        ("Verified snapshot", report["verified_snapshot"]),
        ("Normalized data", assessment["normalized_sha256"]),
        ("Captured in UTC", assessment["observed_at_utc"]),
        ("Calendar", f"{assessment['calendar']} · exchange-calendars {assessment['calendar_version']}"),
        ("Independent source", events["source"]),
        ("Evidence digest", events["evidence_sha256"]),
    ]
    for source in assessment["sources"]:
        items.append((", ".join(source["symbols"]),
                      f"{source['retrieval_basis'].replace('_', ' ')} · {source['retrieval_upper_bound_utc']}"
                      f" · {source['volume_basis'].replace('_', ' ')}"))
    if report.get("inventory"):
        inventory = report["inventory"]
        items.append(("Staged inventory", inventory["inventory"]))
        items.append(("Staged in UTC", inventory["observed_at_utc"]))
        items.extend((f"Staged file · {name}", sha) for name, sha in inventory["files"].items())
    rows = "".join(f"<dt>{_text(key)}</dt><dd>{_text(value)}</dd>" for key, value in items)
    return f'<details><summary>Snapshot and evidence</summary><dl>{rows}</dl></details>'


def render_history_dashboard(report: dict) -> str:
    """Render a fresh result from qualify(). Do not accept a persisted HTML or JSON payload."""
    assessment = report["current_assessment"]
    panel = report["panel"]
    events = report["independent_events"]
    if (report["purpose"] != "historical_quality_only" or report["research_authorized"] is not False
            or report["schema"] != 1 or assessment["schema"] != 2 or panel != assessment["panel"]
            or report["through"] != assessment["through"] or report["start"] != panel["expected_first"]
            or report["through"] != panel["expected_last"] or report["status"] not in {"PASS", "BLOCKED"}):
        raise ValueError("Expected a current, bounded historical qualification report")
    inventory = report.get("inventory")
    if inventory:
        if (inventory["through"] != report["through"] or inventory.get("window_first") != report["start"]
                or inventory.get("window_last") != report["through"]):
            raise ValueError("Dashboard requires matching delivery and snapshot cutoffs")
        if (inventory["funds"].keys() != STARTS.keys() or (panel["expected_returns"]
                and inventory["evidence_sha256"] != events["evidence_sha256"])):
            raise ValueError("Staged funds or independent evidence differ from qualification")
    checks = report["funds"]
    if (checks.keys() != STARTS.keys() or events["funds"].keys() != STARTS.keys()
            or report["funds_passing"] != sum(f["status"] == "PASS" for f in checks.values())
            or any(f["status"] != ("BLOCKED" if f["blockers"] else "PASS") for f in checks.values())):
        raise ValueError("Inconsistent fund qualification status or count")
    if report["status"] == "PASS" and (
            report["blockers"] or assessment["issues"] or not events["evidence_sha256"] or panel["status"] != "PASS" or events["status"] != "PASS"
            or panel["common_sessions"] != panel["expected_sessions"]
            or panel["common_returns"] != panel["expected_returns"]
            or any(report["funds"][s]["status"] != "PASS" or report["funds"][s]["blockers"]
                   or events["funds"][s]["status"] != "PASS" for s in STARTS)):
        raise ValueError("Dashboard qualification contradicts underlying checks")
    first, last = date.fromisoformat(report["start"]), date.fromisoformat(report["through"])
    dates = xnys(first, last).sessions_in_range(first, last)
    index = {day.date().isoformat(): i for i, day in enumerate(dates)}
    if len(index) != panel["expected_sessions"] or len(index) - 1 != panel["expected_returns"]:
        raise ValueError("Historical dashboard requires a matching XNYS calendar")
    total = len(STARTS)
    passed = sum(check["status"] == "PASS" for check in events["funds"].values())
    rows = "".join(_fund(report, symbol, index) for symbol in STARTS)
    absent = [s for s in STARTS if sum(g["sessions"] for g in panel["gaps_by_symbol"][s]) == len(index)]
    if absent:
        prompt = "No snapshot closes for " + ", ".join(absent) + " in the shared window."
    elif panel["gaps"]:
        prompt = "Inspect shared gaps before comparing returns."
    elif report["status"] == "BLOCKED":
        prompt = "Inspect qualification blockers before using the snapshot."
    else:
        prompt = "Automated checks passed. A separate research decision is required."
    if inventory and absent:
        missing = [s for s in absent if not any(inventory["funds"][s][key] for key in ("raw", "adj"))]
        if missing:
            prompt += " The staged delivery also lacks prices for " + ", ".join(missing) + "."
    longest = panel["longest_run"]
    run = (f"{_count(longest['sessions'], 'session')} · {_span(longest['first'], longest['last'])}"
           if longest else "No shared sessions")
    styles = Path(__file__).with_name("history_dashboard.css").read_text()
    reasons = list(dict.fromkeys([*report["blockers"], *assessment["issues"]]))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>QuantLab · Historical data quality · {last}</title><style>{styles}</style></head>
<body><main>
<header>
  <div class="brand"><strong>QuantLab</strong><span>Private snapshot · {_text(assessment['provider'])}</span></div>
  <div class="heading"><h1>Historical data quality</h1><div>Qualification {_badge(report['status'])}</div></div>
  <p>Shared window · {first} – {last} · XNYS regular closes</p>
</header>
<section aria-label="Coverage summary" class="overview">
  <dl class="stats">
    <div><dt>ETFs present</dt><dd>{total - len(absent)} <small>/ {total}</small></dd></div>
    <div><dt>Shared closes</dt><dd>{panel['common_sessions']:,} <small>/ {len(index):,}</small></dd></div>
    <div><dt>Shared returns</dt><dd>{panel['common_returns']:,} <small>/ {panel['expected_returns']:,}</small></dd></div>
    <div><dt>Independent action passes</dt><dd>{passed} <small>/ {total}</small></dd></div>
  </dl>
  <p class="prompt">{prompt}</p>
  <details id="window"><summary>Qualification and shared gaps</summary>
    {_list(reasons) or '<p>No dataset blockers.</p>'}
    <p><b>Longest continuous run</b> · {run}</p>{_gaps(panel['gaps'])}
    <p>A shared return requires two adjacent closes for every ETF. This count measures date coverage alone.</p>
  </details>
</section>
{_progress(report, index)}
{_inventory(report.get('inventory'))}
<section class="funds" aria-labelledby="coverage">
  <div class="heading"><h2 id="coverage">ETF coverage</h2>
    <div class="legend"><span>Present</span><span>Gap</span></div>
  </div>
  <p>Open a fund for exact dates and blockers. Source returns use the full history. Qualification uses the shared window.</p>
  <div class="grid labels" aria-hidden="true">
    <span>ETF</span><span class="axis">{first}<span>{last}</span></span>
    <span>Missing</span><span>Source returns</span><span>Independent actions</span><span>Qualification</span>
  </div>
  {rows}
</section>
<footer>
  <p>The bars show the shared window. Source returns include earlier history. Independent actions cover returns
  after the opening close on {first}. Unverified actions cannot establish zero distributions.</p>
  <p>Return gaps compare adjusted growth with cash and split proceeds. Factor gaps test backward adjustment.
  Both use a tolerance of one basis point (0.01%). Diagnostics suggest possible explanations.</p>
  {_audit(report)}
  <p>Private data quality review only. A separate research decision is required before any market study.</p>
</footer>
</main></body></html>"""
