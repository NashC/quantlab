"""Standalone, script-free horizon review for the synthetic P21 exercise."""

from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.observation_plan import CASES

_LABELS = {"routine": "On schedule", "revision": "Late delivery and correction", "outage": "Missing fill price"}
_ACTIONS = {
    "RECONCILED": "All decisions and simulated fills reconciled. This completes the exercise.",
    "REVIEW_REQUIRED": "Keep the original decisions. Review the late delivery and the corrected close before resuming.",
    "UNRESOLVED": "Hold the last verified mark. Recover the missing close and replay before reporting a final balance.",
}


def _money(value):
    return "—" if value is None else f"${D(value):,.2f}"


def _weight(value):
    return "—" if value is None else f"{D(value):.2%}"


def _time(value):
    return value[:10] + " " + value[11:19] if value else "—"


def _table(title, columns, data):
    head = "".join(f'<th scope="col">{escape(c)}</th>' for c in columns)
    rows = []
    for first, *values in data:
        cells = "".join(f"<td>{escape(v)}</td>" for v in values)
        rows.append(f'<tr><th scope="row">{escape(first)}</th>{cells}</tr>')
    return f"""<div class="metrics" tabindex="0" role="region" aria-label="{escape(title)}">
    <table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"""


def _case(name, case, rule):
    account = case["account"]
    marks = account["marks"]
    fills = {f["fill_date"]: f for f in account["fills"]}
    tickets = []
    evidence = []
    for ticket, link in zip(case["decisions"], case["chain"], strict=True):
        day = ticket["fill_date"]
        fill = fills.get(day, {})
        tickets.append((ticket["signal_date"], ticket["status"], _weight(ticket["spy_weight"]),
                        fill.get("status", "—"), day, _time(ticket["cutoff_utc"]),
                        _time(fill.get("received_utc")), _money(fill.get("cost_usd"))))
        findings = [ticket["reason"]]
        if ticket["statistic"] is not None:
            metric = "252-session return" if rule == "momentum" else "63-session annualized volatility"
            findings.append(f"{metric} from {ticket['window_start']} through {ticket['signal_date']} "
                            f"was {_weight(ticket['statistic'])}.")
        for label, key in (("Missing", "missing"), ("Revised", "revisions")):
            if ticket[key]:
                findings.append(label + " " + ", ".join(ticket[key]) + ".")
        if fill.get("blocked_by"):
            findings.append("Waiting for " + fill["blocked_by"] + ".")
        if fill.get("status") == "FILLED":
            findings.append(f"SPY close ${fill['spy_close']}, BIL close ${fill['bil_close']}.")
        evidence.append(f"""<li><b>{day}</b> · {escape(' '.join(findings))}
        <dl><dt>Evidence</dt><dd>{escape(ticket['evidence_sha256'])}</dd>
        <dt>Decision chain</dt><dd>{escape(link)}</dd></dl></li>""")
    title = _LABELS[name]
    table = _table(title + " decisions", ("Signal close", "Decision", "SPY target", "Fill",
                   "Planned fill", "Cutoff UTC", "Receipt UTC", "Fee"), tickets)
    ledger = _table(title + " ledger", ("Session", "Action", "Cash", "SPY", "BIL", "Drift", "Fees",
                    "Account", "Passive", "Reconciled UTC"),
                    ((m["date"], m["action"], _money(m["cash_usd"]), _money(m["spy_usd"]),
                      _money(m["bil_usd"]), f'{D(m["drift"])*100:+.2f} pp', _money(m["cost_usd"]),
                      _money(m["wealth_usd"]), _money(m["benchmark_usd"]), _time(m["reconciled_utc"]))
                     for m in marks))
    action = _ACTIONS[case["review"]]
    if case["pending"]:
        action = "Pending fill on " + ", ".join(case["pending"]) + ". " + action
    elif case["review"] == "REVIEW_REQUIRED":
        missed = [d["fill_date"] for d in case["decisions"] if d["status"] == "MISSED"]
        corrected = sorted({day for d in case["decisions"] for day in d["revisions"]})
        action = f"Missed {', '.join(missed)}. Review the correction to {', '.join(corrected)}. Earlier decisions stand."
    label = case["review"].replace("_", " ").title()
    last = marks[-1]["date"] if marks else "none"
    return f"""<section id="{name}"><h2>{title} <span>{label}</span></h2>
    <p class="caption">{case['timely']} orders · {case['missed']} missed · {case['paused']} paused ·
    {len(case['pending'])} pending · Last verified close {last}</p>
    <p class="takeaway">{escape(action)}</p>
    <p class="caption narrow">Scroll the table for planned dates, timestamps and fees.</p>{table}
    <details><summary>Decision evidence and exceptions</summary><ul>{''.join(evidence)}</ul></details>
    <details><summary>Daily ledger · {len(marks)} closes</summary>{ledger}</details></section>"""


def render(body):
    require(body["mode"] == "SYNTHETIC_REHEARSAL" and body["prospective_approved"] is False
            and body["trading_enabled"] is False and body["research_authorized"] is False,
            "Expected rehearsal only")
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    links = "".join(f'<a href="#{k}">{v}</a>' for k, v in _LABELS.items())
    cases = "".join(_case(name, body["cases"][name], body["rule"]) for name in CASES)
    rule = {"momentum": "Momentum", "volatility": "Volatility targeting"}[body["rule"]]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'"><title>Paper rehearsal · {rule} · QuantLab</title>
    <style>{style}
    section{{margin:18px 0;scroll-margin-top:12px}}nav,h2{{display:flex;flex-wrap:wrap;gap:10px 20px}}
    a,h2 span{{color:var(--a);font-size:14px;font-weight:600;letter-spacing:0}}
    h2{{align-items:center;justify-content:space-between}}section:not(#routine) h2 span{{color:var(--b)}}
    tbody tr:first-child td{{font:inherit}}td,th{{padding:9px}}details{{margin-top:16px}}
    summary{{font-size:14px}}details .metrics{{max-height:330px;margin-top:10px}}
    .metrics thead th{{position:sticky;top:0;background:var(--paper)}}li{{margin-top:16px}}
    .narrow{{display:none}}
    @media(max-width:1050px){{
      .narrow{{display:block}}
      .metrics tr th:first-child{{position:sticky;left:0;background:var(--paper);z-index:1}}
      .metrics thead tr th:first-child{{z-index:2}}
      section>.metrics th,section>.metrics td{{padding:9px 5px;font-size:12px}}
    }}
    @media(max-width:370px){{section>.metrics th,section>.metrics td{{font-size:11px;padding:9px 3px}}}}
    </style></head><body>
    <header><div><strong>QuantLab</strong><span>Operations review</span><small>Synthetic only</small></div></header>
    <main><div class="period">{rule} · SPY / BIL<span>Review at {_time(body['review_utc'])} UTC</span></div>
    <h1>Paper observation rehearsal</h1><p class="intro">Six monthly decisions using invented prices.
    No prospective observation is active. All orders and fills are simulated.
    A missing price leaves the ledger open until the gap is resolved.</p>
    <nav aria-label="Delivery exercises">{links}</nav>{cases}
    <section class="notes"><h2>Reading the ledger</h2>
    <p>Both accounts start with $10,000. Passive buys 80% SPY and 20% BIL at the first scheduled close.
    The rule trades at the close following a month-end signal. Each dollar traded costs 5 basis points.
    Drift measures the difference between actual SPY weight and its last filled target in percentage points.
    Reconciliation waits for all earlier closes. Timestamps use UTC.</p>
    <dl><dt>Plan</dt><dd>{escape(body["plan_sha256"])}</dd><dt>Deliveries</dt>
    <dd>{escape(body["deliveries_sha256"])}</dd><dt>Result</dt><dd>{digest(json_bytes(body))}</dd></dl></section>
    <footer>Offline rehearsal · No market performance evidence or trading authorization</footer></main></body></html>"""
