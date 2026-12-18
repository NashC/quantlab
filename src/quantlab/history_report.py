"""Private, offline, matched comparisons from the P29 receipt."""

from base64 import b64encode
from decimal import Context, Decimal as D, localcontext
from hashlib import sha256
from html import escape
from pathlib import Path

from quantlab import equity_mix
from quantlab.codec import digest, json_bytes
from quantlab.equity_report import LABELS, _capture
from quantlab.forecast_report import _money, _pct, _pp, _table
from quantlab.historian import require

PERIODS = ["2008–2025", "2008–2019", "2020–2025", *map(str, range(2008, 2026))]
SCRIPT = """
const cost = document.querySelector('#cost'), period = document.querySelector('#period');
function refresh(){
  for (const el of document.querySelectorAll('[data-cost]')) el.hidden = el.dataset.cost !== cost.value;
  for (const el of document.querySelectorAll('[data-period]')) el.hidden = el.dataset.period !== period.value;
  document.querySelector('#heading').textContent = period.value + ' · ' + cost.value + ' bp';
}
cost.onchange = period.onchange = refresh;
refresh();
"""


def _interval(accounts, i):
    rows = {k: a["periods"][i-1] if i else a for k, a in accounts.items()}
    matched = []
    for level in equity_mix.LEVELS:
        spy, broad = rows[f"spy_{level}"], rows[f"broad_{level}"]
        diff = D(spy["total_return"]) - D(broad["total_return"])
        relief = D(broad["max_drawdown"]) - D(spy["max_drawdown"])
        matched.append((f"{level}%", _pct(spy["total_return"]), _pct(broad["total_return"]), _pp(diff, True),
                        _pct(spy["max_drawdown"]), _pct(broad["max_drawdown"]), _pp(relief, True)))
    pairs = _table("Matched weights", ["Equity", "SPY return", "Broad return", "SPY lead", "SPY loss",
                                      "Broad loss", "SPY loss relief"], matched)
    totals = _table("Selected period", ["Portfolio", "Net return", "Max drawdown", "Costs"],
                    [(label, _pct(rows[k]["total_return"]), _pct(rows[k]["max_drawdown"]), _money(rows[k]["cost_usd"]))
                     for k, label in LABELS.items()])
    return f'<div data-period="{PERIODS[i]}" hidden>{pairs}<h3>All accounts</h3>{totals}</div>'


def _case(case):
    accounts = case["accounts"]
    require(accounts.keys() == LABELS.keys() and all(
        [p["name"] for p in a["periods"]] == PERIODS[1:] and
        [s["name"] for s in a["stress"]] == ["2008", "2020 Q1", "2022", "2025 Q2"]
        for a in accounts.values()), "Incomplete history report")
    rows, stress = [], []
    for key, label in LABELS.items():
        a = accounts[key]
        rows.append((label, _money(a["ending_wealth_usd"]), _pct(a["cagr"]), _pct(a["max_drawdown"]),
                     a["trough"] or "—", a["recovery"] or ("Pending" if a["trough"] else "—"),
                     _capture(a["upside_capture"]), _capture(a["downside_capture"]), _pct(a["turnover"])))
        stress.append((label, *(_pct(s["total_return"]) + " / " + _pct(s["max_drawdown"]) for s in a["stress"]),
                       _pct(a["worst_rolling_return"]), a["worst_rolling_start"], a["worst_rolling_through"]))
    table = _table("Full history", ["Portfolio", "Wealth", "CAGR", "Max drawdown", "Trough", "Recovery",
                                   "Up capture", "Down capture", "Turnover"], rows)
    crises = _table("Stress", ["Portfolio", "2008", "2020 Q1", "2022", "2025 Q2", "Worst 252", "Start", "End"], stress)
    intervals = "".join(_interval(accounts, i) for i in range(len(PERIODS)))
    return f"""<div data-cost="{case['cost_bp']}" hidden>{intervals}
    <h2>Full history · 2008–2025</h2>
    <p>Monthly 80% SPY and 20% BIL rose in {case['up_months']} months, fell in {case['down_months']}
    and was flat in {case['flat_months']}. Capture divides the sum of monthly returns by the benchmark sum
    within each group. Turnover accumulates over the full history.</p>{table}
    <h2>Stress and rolling losses · 2008–2025</h2>
    <p>Each stress cell shows return / maximum drawdown. The final columns identify the worst
    overlapping 252-session return and its dates.</p>{crises}</div>"""


def render(packet):
    body = packet["result"]
    equity_mix.verify(body["targets"])
    screen = body["screen"]
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and screen["state"] == "READY"
            and screen["expected"] == screen["common"] == 4529
            and [c["cost_bp"] for c in body["cases"]] == [5, 15], "Incomplete P29 results")
    with localcontext(Context(prec=70)):
        sections = "".join(map(_case, body["cases"]))
    options = "".join(f"<option>{name}</option>" for name in PERIODS)
    notes = screen["limitations"] + [f"{k} · {w}" for k, row in sorted(screen["instruments"].items()) for w in row["warnings"]]
    warnings = "".join(f"<li>{escape(w)}</li>" for w in notes)
    hashes = [("P29 result", digest(json_bytes(packet))), ("P29 plan", packet["plan_sha256"]),
              ("P28 result", body["equity_sha256"]), ("ETF pin", screen["inputs"]["bundle_sha256"])]
    hashes.extend((f"{c['cost_bp']} bp · {label}", c["accounts"][key]["ledger_sha256"])
                  for c in body["cases"] for key, label in LABELS.items())
    records = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    signature = b64encode(sha256(SCRIPT.encode()).digest()).decode()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{signature}'; base-uri 'none'; form-action 'none'"><title>Equity history · QuantLab</title>
    <style>{style}
    .filters{{display:flex;flex-wrap:wrap;gap:16px;margin:16px 0}}label{{font-weight:650;flex:1;min-width:170px}}
    select{{font:inherit;display:block;margin-top:6px;width:100%;padding:10px;border:1px solid var(--line);
    color:var(--ink);background:var(--paper);border-radius:8px}}
    section{{margin-bottom:18px}}p{{max-width:820px}}th,td{{padding:10px 7px}}tbody tr:first-child td{{font:inherit}}
    .metrics{{margin:12px 0 26px}}tbody th{{position:sticky;left:0;background:var(--paper)}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Equity history</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2008–2025<span>12 ETFs · 4,529 closes · Previously seen history</span></div>
    <h1>Did the equity mix matter across periods?</h1>
    <p class="intro">Compare SPY with equal parts SPY, IWM, EFA, EEM and VNQ at the same equity weight.
    Both keep 20% in BIL and divide the rest equally across AGG, TLT, TIP, LQD, GLD and DBC.</p>
    <section><div class="filters"><label>Comparison period<select id="period">{options}</select></label>
    <label>Cost per traded dollar<select id="cost"><option value="5">5 basis points</option>
    <option value="15">15 basis points</option></select></label></div>
    <h2 id="heading" aria-live="polite"></h2>
    <p>Returns are cumulative after costs. Loss means maximum drawdown within the period.
    Positive lead means a higher return for SPY. Positive relief means a smaller loss for SPY.
    Both differences use percentage points.</p>{sections}</section>
    <section><h2>How to interpret the periods</h2>
    <p>Each account began with $10,000 on 2 January 2008. Positions carry across calendar boundaries.
    Each later period starts at the preceding close and resets its drawdown peak. The 2020–2025 slice
    therefore differs from P28’s fresh start. Actual dollar costs reflect the balance entering each period.</p>
    <p>All portfolios reset at the first monthly close except Hold 80/20, which buys SPY and BIL once.
    P27 equal weight divides 80% equally among the eleven funds besides BIL. No final sale or tax is modeled.
    The choice of surviving funds and repeated comparisons limit what history can establish.</p>
    <details><summary>Data warnings and receipt hashes</summary><ul>{warnings}</ul><dl>{records}</dl></details>
    </section></main><script>{SCRIPT}</script></body></html>"""
