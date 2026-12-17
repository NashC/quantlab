"""Private, standalone P20 scenario comparisons. Display only verified result fields."""

import base64
from datetime import date
from decimal import Context, Decimal as D, localcontext
import hashlib
from html import escape
import json
from pathlib import Path
import re

_ASSETS = Path(__file__).parent
_METRICS = {
    "total_return": "Total return", "max_drawdown": "Max drawdown", "mean_spy_weight": "Mean SPY",
    "ending_wealth_usd": "Ending wealth", "turnover": "Turnover", "cost_usd": "Trading costs",
}
_CONTROLS = ("passive", "monthly", "matched", "lagged")


def _dates(item):
    start, end = (date.fromisoformat(item[k]) for k in ("start", "through"))
    if start > end:
        raise ValueError("Reversed robustness interval")
    return start.isoformat(), end.isoformat()


def _periods(row):
    return [row["summary"], *row["folds"], *row["stress"]]


def _number(item, key):
    value = D(item[key])
    if (not value.is_finite()
            or (key in ("max_drawdown", "mean_spy_weight") and not 0 <= value <= 1)
            or (key in ("cost_usd", "turnover") and value < 0)
            or (key == "ending_wealth_usd" and value <= 0)
            or (key == "total_return" and value <= -1)):
        raise ValueError("Invalid robustness metric")
    return -value if key == "max_drawdown" else value


def _gap(value, money):
    amount = abs(value) if money else abs(value) * 100
    unit = f"${amount:,.2f}" if money else f"{amount:,.2f} pp"
    if 0 < amount < D("0.005"):
        unit = "<$0.01" if money else "<0.01 pp"
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return [sign + unit, float(value)]


def _row(row, controls):
    # Use the original decimal strings for all displayed differences. Only
    # the lengths of the decorative bars use floating point.
    result = {k: row[k] for k in ("key", "label", "description", "ledger_sha256")}
    metrics = []
    for i, period in enumerate(_periods(row)):
        values = {}
        for key in _METRICS:
            value = _number(period, key)
            money = key.endswith("_usd")
            display = f"${value:,.2f}" if money else f"{value:.2%}"
            values[key] = [display, {k: _gap(value - _number(other[i], key), money)
                                     for k, other in controls.items()}]
        metrics.append(values)
    return dict(result, periods=metrics)


def _prepare(body):
    payload = {}
    dates = None
    for rule in ("momentum", "volatility"):
        rows = body["rules"][rule]["rows"]
        by_key = {r["key"]: r for r in rows}
        required = {"base", *_CONTROLS, "short", "medium" if rule == "momentum" else "long",
                    "quarterly", "delay", "cost", "combined"}
        if len(rows) != len(required) or set(by_key) != required:
            raise ValueError("Missing or duplicate robustness cases")
        for row in rows:
            current = [_dates(item) for item in _periods(row)]
            dates = dates or current
            if (dates != current or len(row["folds"]) != 9 or len(row["stress"]) != 2
                    or [int(d[0][:4]) for d in dates[1:10]] != list(range(2017, 2026))):
                raise ValueError("Misaligned robustness periods")
            if not re.fullmatch("[0-9a-f]{64}", row["ledger_sha256"]):
                raise ValueError("Invalid ledger digest")
        controls = {k: _periods(by_key[k]) for k in (*_CONTROLS, "base")}
        payload[rule] = [_row(r, controls) for r in rows]
    return dict(rules=payload, dates=dates, controls=_CONTROLS, metrics=_METRICS)


def render(body):
    """Produce a network-free dashboard with aligned dates and no variant ranking."""
    with localcontext(Context(prec=65)):
        data = _prepare(body)
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    script = (_ASSETS / "robust_report.js").read_text()
    style = "\n".join((_ASSETS / f"{name}.css").read_text() for name in ("explore_workspace", "robust_report"))
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    warnings = "".join(f"<li>{escape(note)}</li>" for note in body["warnings"])
    start, through = data["dates"][0]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{sha}'; base-uri 'none'; form-action 'none'">
    <title>Strategy robustness · QuantLab</title><style>{style}</style></head><body>
    <header><div><strong>QuantLab</strong><span>Strategy research</span><small>Exploratory</small></div></header>
    <main><div class="period">{start} – {through}<span>SPY / BIL · Previously seen history</span></div>
    <h1>Strategy robustness</h1>
    <p class="intro">Compare a rule with a control, then check how the gap changes across assumptions,
    calendar years and stress periods.</p>
    <noscript>Enable JavaScript to inspect the offline comparison.</noscript>
    <section class="filters" aria-label="Comparison settings">
    <label>Rule<select id="rule"><option value="momentum">Momentum</option>
    <option value="volatility">Volatility targeting</option></select></label>
    <label>Scenario<select id="case"></select></label>
    <label>Control<select id="control"></select></label>
    <label>Chart metric<select id="metric"></select></label>
    <div class="assumptions"><p id="scenario-note"></p><p id="control-note"></p></div>
    <p id="diagnostic">Select Original rule as the control to isolate a change in assumptions.
    The matched control targets only the original rule’s full-period mean SPY exposure. Individual years and variants may differ.
    It is a retrospective diagnostic that uses hindsight. The lagged control starts at 80% SPY and uses prior-year exposure thereafter.</p>
    </section>
    <h2 class="comparison" aria-live="polite" id="selection"></h2><div id="cards"></div>
    <p class="guide">Gap = scenario minus control. Positive drawdown gaps mean smaller losses.
    Differences use unrounded data. Percentage differences are in percentage points (pp).</p>
    <div class="panels"><section><h2>Assumption sensitivity</h2>
    <p>Full-period results in the original test order. Select a scenario above to inspect its yearly results.</p>
    <div id="cases"></div></section>
    <section><h2>Year by year</h2>
    <p>Positions carry forward. Each year starts from the prior closing wealth or initial cash.
    Drawdown peaks reset for each window.</p><div id="years"></div></section></div>
    <section class="stress"><h2>Stress periods</h2><p>Close to close on the dates shown.
    Ending balances and dollar costs reflect the account size during that period.</p><div id="stress"></div></section>
    <p class="guide">Bars share a scale within each table. They show the size and direction of each gap around zero.
    The scenarios overlap and cannot establish future performance.</p>
    <section class="notes"><h2>How to read the comparisons</h2>
    <p>Momentum targets 80% SPY after a positive trailing return and zero otherwise. Volatility targeting
    divides 10% by annualized SPY volatility and caps SPY at 80%. BIL holds the balance.
    The original rules use 252 and 63 daily returns respectively.</p>
    <p>All accounts start with $10,000. Signals use the month-end close and ordinarily trade at the next close.
    Quarterly signals use the last close of each quarter. Delays affect trades after entry.
    Controls always pay 5 bp per dollar traded. To measure the cost of added slippage, compare that scenario
    with the original rule. Turnover includes both trade legs and entry. No terminal sale is assumed.</p>
    <h2>Source and limitations</h2><ul>{warnings}</ul>
    <details><summary>Source and selected ledger hashes</summary><dl><dt>P18 packet</dt>
    <dd>{escape(body["source_sha256"])}</dd><dt>Scenario</dt><dd id="scenario-hash"></dd>
    <dt>Control</dt><dd id="control-hash"></dd></dl></details></section>
    <footer>Private offline research · No formal qualification or trading authorization</footer></main>
    <script type="application/json" id="data">{payload}</script><script>{script}</script></body></html>"""
