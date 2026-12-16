"""Replay a recorded comparison before publishing a self-contained, read-only view."""

import base64
import hashlib
import json
from decimal import Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab import explore, explore_inputs
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.study_review import _write_new

ASSETS = Path(__file__).parent
LABELS = {"hold": "Buy & hold", "reset": "Quarterly"}


def _money(value):
    return f"${D(value):,.2f}"


def _percent(value):
    return f"{D(value):.2%}"


def _series(result):
    data = {}
    with localcontext(prec=60):
        for name, ledger in result["ledgers"].items():
            cost = turnover = D(0)
            path = []
            for row in ledger:
                cost += D(row["cost_usd"])
                turnover += D(row["turnover"])
                path.append([float(row["wealth_usd"]), -float(row["drawdown"]), float(turnover), float(cost)])
            data[name] = path
    return data


def _results(report):
    result = report["result"]
    metrics = result["summary"]
    rows = []
    for field, title, fmt in (
        ("ending_wealth_usd", "Final wealth", _money), ("cagr", "CAGR", _percent),
        ("max_drawdown", "Max drawdown", lambda v: _percent(-D(v))),
        ("turnover", "Turnover", _percent), ("cost_usd", "Trading costs", _money),
    ):
        cells = "".join(f"<td>{fmt(metrics[name][field])}</td>" for name in LABELS)
        rows.append(f'<tr><th scope="row">{title}</th>{cells}</tr>')
    dates = report["common_sessions"]

    def jump(name, field, label):
        day = metrics[name]["drawdown"][field]
        if day is None:
            return "Open"
        if day == "initial_cash":
            return "Initial cash"
        return (f'<button type="button" data-session="{dates.index(day)}" '
                f'aria-label="{escape(LABELS[name])} {label.lower()} on {day}">{day}</button>')

    for field, label in (("peak", "Prior high"), ("trough", "Drawdown low"), ("recovery", "Recovered")):
        cells = "".join(f'<td>{jump(name, field, label)}</td>' for name in LABELS)
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    names = "".join(f'<th scope="col"><i class="{k}"></i>{escape(v)}</th>' for k, v in LABELS.items())
    legend = "".join(f'<span><i class="{k}"></i>{escape(v)} <strong id="{k}"></strong></span>'
                     for k, v in LABELS.items())
    buttons = "".join(f'<button type="button" aria-pressed="{str(i == 0).lower()}">{v}</button>'
                      for i, v in enumerate(("Wealth", "Drawdown", "Turnover", "Costs")))
    diff = D(metrics["reset"]["ending_wealth_usd"]) - D(metrics["hold"]["ending_wealth_usd"])
    relief = (D(metrics["hold"]["max_drawdown"]) - D(metrics["reset"]["max_drawdown"])) * 100

    def change(value, unit, up, down):
        return f"{unit} {up if value > 0 else down}" if value else "unchanged"

    delta = change(diff, _money(abs(diff)), "higher", "lower")
    loss = change(relief, f"{abs(relief):.2f} percentage points", "smaller", "larger")
    trades = {}
    for row in result["ledgers"]["reset"]:
        if row["action"] != "hold":
            who = "Entry per portfolio" if row["action"] == "entry" else "Quarterly reset"
            trades[row["date"]] = f'{who} · {_money(row["traded_usd"])} traded · {_money(row["cost_usd"])} cost'
    count = sum(row["action"] == "rebalance" for row in result["ledgers"]["reset"])
    payload = json_bytes(dict(dates=dates, paths=_series(result), trades=trades)).decode().replace("<", "\\u003c")
    return f"""<div class="grid">
    <section class="plot"><div class="tabs" role="group" aria-label="Chart metric">{buttons}</div>
    <div class="readings"><time></time>{legend}</div>
    <svg id="plot" role="img" aria-label="Portfolio comparison"></svg>
    <input type="range" aria-label="Trading session" min="0" max="{len(report['common_sessions'])-1}"
           value="{len(report['common_sessions'])-1}">
    <div id="trade"></div><div class="caption" id="caption"></div></section>
    <section class="table"><h2>Full period</h2><table><thead><tr><th scope="col">Metric</th>{names}</tr></thead>
    <tbody>{''.join(rows)}</tbody></table>
    <p class="takeaway">After {count} quarterly {"reset" if count == 1 else "resets"}, final wealth was <b>{delta}</b> and the largest drawdown
    was <b>{loss}</b> compared with holding.</p></section></div>
    <script type="application/json" id="paths">{payload}</script>"""


def render(report, receipt_hash):
    scored = "result" in report
    symbols = ", ".join(escape(key.removeprefix("US:")) for key in report["instruments"])
    title = "Rebalancing QQQ and BIL" if scored else f"Data check · {symbols}"
    issues = [f"{key} · {msg}" for key, item in report["instruments"].items() for msg in item["blockers"]]
    warnings = [f"{key} · {msg}" for key, item in report["instruments"].items() for msg in item["warnings"]]

    def items(messages):
        return "".join(f"<li>{escape(m)}</li>" for m in messages)

    if scored:
        body = _results(report)
        description = ("Both portfolios start with $10,000 in 80% QQQ and 20% BIL. One holds the original shares "
                       "and reinvests distributions. The other restores the target weights each quarter.")
        status = "Ledger replay matched"
    else:
        status = "Blocked" if issues else "Ready for comparison"
        description = "No portfolio returns were published."
        body = '<section class="notice"><h2>No score</h2><ul>' + items(issues or [
            "The inputs passed. Open a completed run receipt to view its comparison."]) + "</ul></section>"
    check = report["checkpoint"]
    source = f'EODHD · {escape(check["vintage"])} vintage · {check["responses"]:,} responses'
    source += " · " + ("D5 handoff" if report["input_format"] == "d5_handoff" else "Local pin")
    notes = warnings + report["limitations"]
    if scored:
        notes += ["Trades run at the first close of each new quarter, after that session’s return. "
                  "Both portfolios pay 5 bp per dollar bought or sold, including entry. No extra slippage or final sale.",
                  "Turnover sums the value bought and sold divided by pre-trade wealth at each close, including entry. "
                  "CAGR is the compound annual growth rate. Select a date in the table to inspect the largest drawdown. Open means the prior high was not regained."]
    hashes = {"Receipt": receipt_hash, "Manifest": report["bundle_sha256"], "Dataset": report["dataset_sha256"],
              "Quality snapshot": report["quality_sha256"]}
    if scored:
        hashes["Result"] = report["result_sha256"]
        hashes.update({LABELS[k] + " ledger": v["ledger_sha256"] for k, v in report["result"]["summary"].items()})
    proof = "".join(f"<dt>{escape(key)}</dt><dd>{escape(val)}</dd>" for key, val in hashes.items())
    script = (ASSETS / "explore_workspace.js").read_text() if scored else ""
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    css = (ASSETS / "explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{sha}'; base-uri 'none'; form-action 'none'">
    <title>{title} · QuantLab</title><style>{css}</style></head><body>
    <header><div><strong><svg width="30" height="26" viewBox="0 0 30 26" aria-hidden="true">
    <path d="M2 20L10 8L17 15L27 3M2 25L10 17L17 22L27 12" fill="none" stroke="currentColor" stroke-width="3"/>
    </svg>QuantLab</strong><span>Portfolio research</span><small>Exploratory</small></div></header>
    <main><div class="period">{report["start"]} &nbsp;—&nbsp; {report["through"]}
    <span>{len(report["common_sessions"]):,} of {report["expected_sessions"]:,} closes</span></div>
    <h1>{title}</h1><p class="intro">{description}</p>{body}
    <div class="source"><span>{source}</span><b>{status}</b></div>
    <section class="notes"><h2>Assumptions and warnings</h2><ul>{items(notes)}</ul>
    <details><summary>Source and ledger hashes</summary><dl>{proof}</dl></details></section>
    <footer>Private offline workspace · Exploratory results are ineligible for formal registration.</footer>
    </main><script>{script}</script></body></html>"""


def export(args):
    out = args.out
    require(out.suffix == ".html" and out.parent.is_dir() and not out.exists() and not out.is_symlink()
            and not any((p / ".git").exists() for p in out.resolve().parents)
            and not out.resolve().is_relative_to(Path.home() / ".quantlab" / "recovery")
            and not out.resolve().is_relative_to(args.bundle.resolve()),
            "Choose a new .html file outside Git, recovery and the input bundle")
    dataset, inputs = explore_inputs.read_bundle(args.bundle, args.handoff_sha256)
    raw = explore_inputs._read(args.receipt, 128 << 20)
    receipt = json.loads(raw)
    require(json_bytes(receipt) == raw, "Expected canonical receipt bytes")
    report = explore.replay(dataset, inputs, receipt)
    _write_new(out, render(report, digest(raw)).encode())
    print(json.dumps(dict(state=report["state"], output=str(out), research_authorized=False)))
    if report["state"] == "BLOCKED":
        raise SystemExit(2)
