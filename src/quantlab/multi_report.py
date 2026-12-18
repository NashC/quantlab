"""Private P27 dashboard. Only the static, hashed viewer script may execute."""

from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _money, _pct, _table
from quantlab.historian import require

_NAMES = dict(equal="Equal weight", inverse="Inverse volatility", parity="Risk parity",
              benchmark="Monthly 80/20", passive="Hold 80/20")


def _case(case):
    rows, stress = [], []
    for key, label in _NAMES.items():
        a = case["accounts"][key]
        rows.append((label, _money(a["ending_wealth_usd"]), _pct(a["cagr"]), _pct(a["max_drawdown"]),
                     _pct(a["volatility"]), _money(a["cost_usd"]), _pct(a["turnover"]),
                     _pct(a["worst_rolling_return"]), a["worst_rolling_through"]))
        stress.append((label, *(_pct(s["total_return"]) + " / " + _pct(s["max_drawdown"]) for s in a["stress"]),
                       a["trough"] or "—", a["recovery"] or "Pending"))
    totals = _table("Account results", ["Portfolio", "Wealth", "CAGR", "Max drawdown", "Volatility",
                    "Costs", "Turnover", "Worst 252", "Window end"], rows)
    periods = _table("Stress and recovery", ["Portfolio", "2020 Q1", "2022", "2025 Q2",
                     "Full-period low", "Recovered"], stress)
    bp = case["cost_bp"]
    return f"""<div data-cost="{bp}" hidden>
    <section><h2>Six years from $10,000 · {bp} bp</h2>{totals}
    <p class="caption">Worst 252 shows the lowest net return across all overlapping 252-session windows.
    Turnover counts both legs, including the initial purchase.</p></section>
    <section><h2>Stress periods and recovery</h2>
    <p class="caption">Each period shows return / maximum drawdown from the preceding close or original cash.
    Dates at right refer to the worst drawdown across all six years and the first recovery of that peak.</p>
    {periods}</section></div>"""


def render(packet):
    body = packet["result"]
    screen, cases, orders = body["screen"], body["cases"], body["decisions"]
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and screen["state"] == "READY" and len(orders) == 72
            and [c["cost_bp"] for c in cases] == [5, 15]
            and all(set(c["accounts"]) == set(_NAMES) for c in cases), "Incomplete multi-asset report")
    inputs = screen["inputs"]
    hashes = [("P27 result", digest(json_bytes(packet))), ("P27 plan", packet["plan_sha256"]),
              ("ETF bundle", inputs["bundle_sha256"]), ("Quality snapshot", inputs["quality_sha256"])]
    for case in cases:
        hashes.extend((f"{case['cost_bp']} bp · {v}", case["accounts"][key]["ledger_sha256"])
                      for key, v in _NAMES.items())
    metadata = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    funds = screen["instruments"]
    warnings = [f"{s} · {w}" for s, row in sorted(funds.items()) for w in row["warnings"]]
    notes = "".join(f"<li>{escape(w)}</li>" for w in [*screen["limitations"], *warnings])
    source = Path(__file__).parent
    script = (source / "multi_report.js").read_text()
    signature = b64encode(sha256(script.encode()).digest()).decode()
    style = (source / "explore_workspace.css").read_text()
    payload = json.dumps(dict(cases=cases, decisions=orders, names={s: r["exposure"] for s, r in funds.items()}),
                         sort_keys=True, separators=(",", ":")).replace("<", "\\u003c")
    last = len(cases[0]["accounts"]["equal"]["rolling"]) - 1
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{signature}'; base-uri 'none'; form-action 'none'"><title>Diversified portfolios · QuantLab</title>
    <style>{style}
    section{{margin-bottom:16px}}p{{max-width:940px}}.metrics{{margin-top:14px}}
    th,td{{padding:10px 8px}}tbody tr:first-child td{{font:inherit}}
    .controls{{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}}
    .controls label{{flex:1;min-width:190px;font-weight:600}}
    select{{display:block;margin-top:4px;background:var(--paper);color:var(--ink);border:1px solid var(--line);
    width:100%;font:inherit;padding:10px;border-radius:8px}}
    #history{{display:block;width:100%;height:230px;background:var(--bg);border-radius:10px}}
    #history *{{vector-effect:non-scaling-stroke}}#line0,.legendA{{stroke:var(--a);color:var(--a)}}
    #line1,.legendB{{stroke:var(--b);color:var(--b)}}.readings b{{font-size:15px}}
    input[type=range]{{width:100%;margin:8px 0;accent-color:var(--a);height:30px}}
    output{{font-weight:650;display:block;margin:8px 0}}.caption{{margin:8px 0;color:var(--dim)}}
    @media(max-width:1000px){{th,td{{padding:9px 5px}}tr th:first-child{{position:sticky;left:0;background:var(--paper)}}
    #history{{height:170px}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Multi-asset research</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2020–2025<span>{len(funds)} ETFs · 72 monthly decisions · Previously seen history</span></div>
    <h1>What did diversification change?</h1>
    <p class="intro">Compare three ways to invest 80% across eleven ETFs, with 20% in BIL.
    Both controls start with 80% SPY and 20% BIL. Monthly resets the weights. Hold lets them drift.</p>
    <div class="controls">
    <label>Trading cost<select id="cost"><option value="5">5 basis points</option><option value="15">15 basis points</option></select></label>
    <label>Portfolio<select id="method"><option value="equal">Equal weight</option><option value="inverse">Inverse volatility</option>
    <option value="parity">Risk parity</option></select></label>
    <label>Comparison<select id="control"><option value="benchmark">Monthly 80/20</option>
    <option value="passive">Hold 80/20</option><option value="equal">Equal weight</option></select></label></div>
    <section><h2>Selected portfolio versus comparison</h2>
    <output id="difference" for="cost method control" aria-live="polite"></output>
    <p class="caption">Positive gaps mean more ending wealth or a smaller maximum drawdown for the selected portfolio.</p>
    <p id="frequency"></p></section>
    <section><h2>Rolling 252-session returns</h2>
    <div class="readings"><b class="legendA" id="legendA"></b><b class="legendB" id="legendB"></b></div>
    <svg id="history" viewBox="0 0 1000 250" preserveAspectRatio="none" aria-label="Rolling net returns" role="img">
    <line id="zero" x1="14" x2="986" stroke="currentColor" stroke-dasharray="5 5" opacity=".4"/>
    <polyline fill="none" stroke-width="2" id="line1"/><polyline fill="none" stroke-width="2" id="line0"/>
    <line id="cursor" y1="0" y2="250" stroke="currentColor" opacity=".5"/></svg>
    <input type="range" min="0" max="{last}" value="{last}" id="period" aria-label="Rolling window end">
    <output id="reading" for="period"></output><p class="caption" id="range"></p></section>
    {''.join(_case(c) for c in cases)}
    <section><h2>Target weights and estimated risk</h2>
    <p>Move the slider to inspect a monthly decision. Risk shares measure contributions to estimated variance
    among the eleven non-reserve funds, using 252 completed sessions and 20% covariance shrinkage.
    Risk parity equalizes these contributions. Realized risk can differ.</p>
    <input type="range" min="0" max="71" value="0" id="month" aria-label="Rebalance month">
    <output id="dates" for="month"></output>
    <div class="metrics" role="region" tabindex="0" aria-label="Target weights"><table>
    <thead><tr><th>ETF</th><th>Exposure</th><th>Target</th><th>Risk share</th></tr></thead>
    <tbody id="targets"></tbody></table></div></section>
    <section><h2>How to read this study</h2>
    <p>Compare equal weight with monthly 80/20 to examine the change in holdings.
    Compare inverse volatility or risk parity with equal weight to isolate the sizing rule.
    Overlapping exposures, surviving funds and the use of a previously examined period limit the evidence.
    No prospective or trading approval follows.</p>
    <details><summary>{screen["common"]} shared sessions · {len(warnings)} warnings · Source records</summary>
    <ul>{notes}</ul><dl>{metadata}</dl></details></section></main>
    <script type="application/json" id="payload">{payload}</script><script>{script}</script></body></html>"""
