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
    return f'<ul class="findings">{"".join(rows)}</ul>' if rows else ""


def _checks(checks, diagnostics=None):
    if not checks:
        return "<p>Missing price history.</p>"
    line = _badge(checks["status"])
    if checks["status"] != "UNVERIFIED":
        line += f" · {_count(checks['returns_checked'], 'return')} checked"
        # An incomplete ledger may expose mismatches while another action type is missing.
        if not checks.get("issues"):
            line += f" · {_count(checks['dividends'], 'cash date')} · {_count(checks['splits'], 'split')}"
    if "reason" in checks:
        line += " · " + _text(checks["reason"])
    intervals = [f"{kind.title()} evidence · {data['first']} – {data['through']}"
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


def _history(span):
    dates = _span(span["observed_first"], span["observed_last"])
    exceptions = [f"{day} · {count} rows · {kind}" for kind in ("duplicates", "unexpected")
                  for day, count in span[kind].items()]
    return f"""<p>{span['observed_sessions']:,} of {span['expected_sessions']:,} closes
    since {_text(span['expected_first'])}. Observed range · {dates}</p>
    {_gaps(span['gaps'])}{_list(exceptions)}"""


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
      <h3>{symbol} · Qualification</h3>{_list(checked['blockers']) or '<p>No fund blockers.</p>'}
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
    return _history(span) + _list(f"Invalid bar · {day}" for day in span.get("invalid_bars", []))


def _inventory(inventory):
    if not inventory:
        return ""
    rows, issues = [], []
    counts = {"raw": 0, "adj": 0, "dividends": 0}
    compared = differences = 0
    for symbol in STARTS:
        fund = inventory["funds"][symbol]
        for key in counts:
            counts[key] += fund[key] is not None
        for kind in ("raw", "adj"):
            for day in (fund[kind] or {}).get("invalid_bars", ()):
                issues.append(f"{symbol} · {day} · invalid {kind} bar")
        div = fund["dividends"]
        dividends = "Missing"
        if div:
            dividends = f"{_count(div['rows'], 'row')}<p>{_span(div['first'], div['last'])}</p>"
            if "flags" in div:
                compared += 1
                for flag in div["flags"]:
                    if flag["reason"].startswith("missing_"):
                        issues.append(f"{symbol} · {flag['date']} · {flag['reason'].replace('_', ' ')}")
                    else:
                        differences += 1
                if "compared_first" in div:
                    dates = _span(div["compared_first"], div["compared_through"])
                    dividends += f"<p>{_label(div['source'])} comparison · {dates}, excluding the baseline close.</p>"
                dividends += _findings(div["flags"]) or "<p>No differences in compared records.</p>"
            else:
                dividends += "<p>No independent comparison.</p>"
        rows.append(f"""<div class="staged"><h3>{symbol}</h3>
        <div><b>Raw</b>{_staged_prices(fund['raw'])}</div>
        <div><b>Adjusted</b>{_staged_prices(fund['adj'])}</div>
        <div><b>Dividends</b>{dividends}</div></div>""")
    summary = (f"{counts['raw']} raw histories · {counts['adj']} adjusted histories · "
               f"{counts['dividends']} dividend files")
    if compared:
        summary += f" · {_count(compared, 'fund')} compared · {_count(differences, 'amount difference')}"
    return f"""<section class="inventory"><details>
      <summary>Separate Marilux downloads · {_count(len(inventory['files']), 'file')}</summary>
      <p><b>{summary}</b></p>{_list(issues)}
      <p>Staging only through {_text(inventory['through'])}. These files have no effect on snapshot coverage
      or qualification. Counts use each fund’s full history. Dividend files from the price provider
      cannot independently verify its actions.</p>{"".join(rows)}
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
    first, last = date.fromisoformat(report["start"]), date.fromisoformat(report["through"])
    dates = xnys(first, last).sessions_in_range(first, last)
    index = {day.date().isoformat(): i for i, day in enumerate(dates)}
    if len(index) != panel["expected_sessions"]:
        raise ValueError("Historical dashboard requires a matching XNYS calendar")
    total = len(STARTS)
    passed = sum(check["status"] == "PASS" for check in events["funds"].values())
    rows = "".join(_fund(report, symbol, index) for symbol in STARTS)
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
    <div><dt>ETFs present</dt><dd>{assessment['funds_present']} <small>/ {total}</small></dd></div>
    <div><dt>Shared closes</dt><dd>{panel['common_sessions']:,} <small>/ {len(index):,}</small></dd></div>
    <div><dt>Shared returns</dt><dd>{panel['common_returns']:,} <small>/ {panel['expected_returns']:,}</small></dd></div>
    <div><dt>Independent action passes</dt><dd>{passed} <small>/ {total}</small></dd></div>
  </dl>
  <details id="window"><summary>Qualification and shared gaps</summary>
    {_list(reasons) or '<p>No dataset blockers.</p>'}
    <p><b>Longest continuous run</b> · {run}</p>{_gaps(panel['gaps'])}
    <p>A shared return requires two adjacent closes for every ETF. This count measures date coverage alone.</p>
  </details>
</section>
{_inventory(report.get('inventory'))}
<section class="funds" aria-labelledby="coverage">
  <div class="heading"><h2 id="coverage">ETF coverage</h2>
    <div class="legend"><span>Present</span><span>Gap</span></div>
  </div>
  <p>Open a fund for exact dates, discrepancies and qualification reasons.</p>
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
