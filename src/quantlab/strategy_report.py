"""Self-contained P19 report for a replayed exploratory strategy receipt."""

import base64
from datetime import date
from decimal import Context, Decimal as D, localcontext
import hashlib
from html import escape
import json
from pathlib import Path

from quantlab.diagnostics import drawdown_detail
from quantlab.explore_workspace import _changes, _money, _percent, _series, _trades

_ASSETS = Path(__file__).parent
_LABELS = {"strategy": "Rule", "benchmark": "Passive"}
_RULES = {
    "momentum": ("SPY momentum", "252-session return",
                 "Target 80% SPY when its trailing 252-session total return is positive and zero otherwise."),
    "volatility": ("SPY volatility targeting", "Annualized volatility",
                   "Divide a 10% risk target by annualized SPY volatility over 63 daily returns. "
                   "Cap SPY at 80%, including when volatility is zero. This estimates SPY risk alone."),
}
_FIELDS = (
    ("ending_wealth_usd", "Ending wealth", _money),
    ("total_return", "Total return", _percent),
    ("max_drawdown", "Max drawdown", lambda v: _percent(-D(v))),
    ("mean_spy_weight", "Mean SPY weight", _percent),
    ("turnover", "Turnover", _percent),
    ("cost_usd", "Trading costs", _money),
)


def _chart(body, statistic):
    ledgers = body["ledgers"]
    dates = [r["date"] for r in ledgers["strategy"]]
    index = {day: i for i, day in enumerate(dates)}
    if (len(index) < 2 or dates != sorted(index)
            or dates != [r["date"] for r in ledgers["benchmark"]]):
        raise ValueError("Expected aligned daily ledgers")
    paths = _series(body)
    for name, series in paths.items():
        for point, row in zip(series, ledgers[name], strict=True):
            point.append(float(row["sleeves"]["SPY"]["weight"]))
    trades = _trades(ledgers, _LABELS)
    fills = []
    if [d["fill_date"] for d in body["decisions"]] != [
            r["date"] for r in ledgers["strategy"] if r["action"] in {"entry", "rebalance"}]:
        raise ValueError("Expected exactly one decision for each scheduled fill")
    for decision in body["decisions"]:
        day = decision["fill_date"]
        signal = decision["signal_date"]
        if day not in index or signal >= day or (index[day] and signal != dates[index[day] - 1]):
            raise ValueError("Expected a signal before a matching fill")
        note = (f"{statistic} on {signal} · {_percent(decision['statistic'])} "
                f"→ {_percent(decision['spy_weight'])} SPY target")
        trades[day] = note + "\n" + trades[day]
        fills.append(f'<option value="{index[day]}">{escape(day)} · {_percent(decision["spy_weight"])} SPY</option>')
    payload = json.dumps(dict(dates=dates, paths=paths, trades=trades, pair=list(_LABELS.items())),
                         allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    tabs = "".join(f'<button aria-pressed="{str(i == 0).lower()}">{label}</button>'
                   for i, label in enumerate(("Wealth", "Drawdown", "Turnover", "Costs", "SPY weight")))
    return f"""<section class="plot">
    <div class="tabs" role="group" aria-label="Chart metric">{tabs}</div>
    <div class="readings"><time></time><span><i></i>Rule <strong id="strategy"></strong></span>
    <span><i class="portfolio"></i>Passive <strong id="benchmark"></strong></span></div>
    <svg id="plot" role="img" aria-label="Comparison"></svg>
    <input type="range" aria-label="Trading session" min="0" max="{len(dates)-1}" value="{len(dates)-1}">
    <div id="caption" class="caption"></div>
    <label>Inspect a fill <select id="fills"><option value="">Choose date and target</option>{''.join(fills)}</select></label>
    <div id="trade"></div></section>
    <script id="paths" type="application/json">{payload}</script>"""


def _overview(summary):
    rows = []
    for field, title, fmt in _FIELDS:
        values = "".join(f"<td>{fmt(summary[k][field])}</td>" for k in _LABELS)
        rows.append(f'<tr><th scope="row">{title}</th>{values}</tr>')
    change = _changes(summary, ("benchmark", "strategy"))
    return f"""<section><h2>Full period</h2><div class="metrics" tabindex="0" role="region" aria-label="Full period">
    <table><thead><tr><th scope="col">Metric</th><th scope="col">Rule</th><th scope="col">Passive</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>
    <p class="takeaway">Compared with passive, {change}.</p>
    <p>Both start with $10,000 and pay 5 bp per dollar bought or sold, including entry.
    There is no leverage, extra slippage or terminal sale.</p>
    <p>Mean SPY weight averages the allocations held over daily intervals.
    Turnover sums purchases and sales relative to wealth before costs at each fill.</p></section>"""


def _drawdowns(ledgers):
    rows = []
    for key, label in _LABELS.items():
        account = ledgers[key]
        dates = [date.fromisoformat(r["date"]) for r in account]
        indices = {d: i for i, d in enumerate(dates)}
        episode = drawdown_detail(["initial_cash", *dates], [D(10000), *(D(r["wealth_usd"]) for r in account)])
        if episode is None:
            rows.append(f'<tr><th scope="row">{label}</th><td colspan="5">No decline</td></tr>')
            continue

        def link(field):
            day = episode[field]
            if day is None:
                return "Still below peak"
            if day == "initial_cash":
                return "Opening cash"
            return (f'<button data-session="{indices[day]}" aria-label="{label} {field} {day}">'
                    f'{day}</button>')

        elapsed = episode["days_from_trough"]
        duration = f"{elapsed} days" if episode["recovery"] else f"At least {elapsed} days"
        rows.append(f'<tr><th scope="row">{label}</th><td>{_percent(-episode["loss"])}</td>'
                    f'<td>{link("peak")}</td><td>{link("trough")}</td>'
                    f'<td>{link("recovery")}</td><td>{duration}</td></tr>')
    return f"""<section class="episodes lower"><h2>Deepest drawdowns</h2>
    <div class="metrics" role="region" aria-label="Drawdown dates" tabindex="0"><table>
    <thead><tr><th scope="col">Account</th><th scope="col">Loss</th><th scope="col">Peak</th>
    <th scope="col">Trough</th><th scope="col">Recovery</th><th scope="col">From trough</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>
    <p>Select a date to inspect both accounts on the chart. Each row uses its own worst decline.
    Recovery is the first close back at or above that account’s prior high.</p></section>"""


def _years(folds):
    options, sections = [], []
    for field, label, fmt in _FIELDS:
        default = field == "total_return"
        options.append(f'<option value="{field}"{" selected" if default else ""}>{label}</option>')
        rows = []
        for fold in folds:
            a, b = (fold[k][field] for k in _LABELS)
            diff = D(a) - D(b)
            if field == "max_drawdown":
                diff = -diff
            gap = _money(abs(diff)) if fmt is _money else f"{abs(diff) * 100:,.2f} pp"
            sign = "+" if diff > 0 else "−" if diff < 0 else ""
            rows.append(f'<tr><th scope="row">{int(fold["year"])}</th>'
                        f'<td>{fmt(a)}</td><td>{fmt(b)}</td><td>{sign}{gap}</td></tr>')
        sections.append(f'<tbody id="{field}"{"" if default else " hidden"}>{"".join(rows)}</tbody>')
    return f"""<section class="years"><h2>Year by year</h2>
    <label>Compare <select id="measure">{''.join(options)}</select></label>
    <div class="metrics" role="region" aria-label="Annual comparisons" tabindex="0"><table>
    <thead><tr><th scope="col">Year</th><th scope="col">Rule</th><th scope="col">Passive</th>
    <th scope="col">Rule − passive</th></tr></thead>{''.join(sections)}</table></div>
    <p>Each year starts from the previous year’s ending wealth, or initial cash in the first year.
    Holdings carry over. Annual drawdowns restart the peak at each boundary.
    A positive drawdown gap means a smaller loss. Differences use unrounded values.
    Percentage gaps are in percentage points (pp).</p></section>"""


def render(body):
    """Render checked account paths only. Never consult the live projection."""
    title, statistic, rule = _RULES[body["rule"]]
    summary = body["summary"]["strategy"]
    with localcontext(Context(prec=60)):
        chart = _chart(body, statistic)
        overview = _overview(body["summary"])
        years = _years(body["folds"])
        episodes = _drawdowns(body["ledgers"])
    warnings = "".join(f"<li>{escape(w)}</li>" for w in body.get("warnings", ()))
    css = "\n".join((_ASSETS / f"{name}.css").read_text() for name in ("explore_workspace", "strategy_report"))
    script = "\n".join((_ASSETS / f"{name}.js").read_text() for name in ("explore_workspace", "strategy_report"))
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{sha}'; base-uri 'none'; form-action 'none'">
    <title>{title} · QuantLab</title><style>{css}</style></head><body>
    <header><div><strong>QuantLab</strong><span>Strategy research</span><small>Exploratory</small></div></header>
    <main><div class="period">{escape(summary['start'])} – {escape(summary['through'])}
    <span>{len(body['decisions'])} monthly decisions · Previously seen history</span></div>
    <h1>{title} vs passive</h1>
    <p class="intro">{rule} BIL holds the balance.
    The passive account starts at 80% SPY and 20% BIL and lets the weights drift.</p>
    <div class="grid">{chart}{overview}</div>
    {episodes}
    <div class="grid lower">{years}<section class="notes"><h2>What the test measures</h2>
    <p>The rule uses SPY total returns through each month’s last close.
    Each new allocation takes effect at the next trading close, after that day’s return.
    Weights drift until the next fill. Both accounts reinvest distributions on the ex-date.</p>
    <p>SPY exposure and rebalancing differ between accounts. A smaller drawdown alone cannot
    establish that the signals improved timing.</p>
    <p>Parameters stay fixed across all years. This historical sample was already seen.
    Chronological testing here cannot establish future performance.</p>
    {'<h2>Data warnings</h2><ul>' + warnings + '</ul>' if warnings else ''}
    <details><summary>Source SHA-256</summary><code>{escape(body['source_sha256'])}</code></details>
    </section></div><footer>Private offline research · No formal qualification or trading authorization</footer>
    </main><script>{script}</script></body></html>"""
