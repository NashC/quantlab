"""P28 interactive private comparison with no remote resource dependencies."""

from base64 import b64encode
from decimal import Decimal as D, localcontext
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.equity_mix import LEVELS, verify
from quantlab.forecast_report import _money, _pct, _pp, _signed_cash, _table
from quantlab.historian import require

LABELS = {f"{style}_{n}": f"{label} · {n}%" for style, label in (("spy", "SPY"), ("broad", "Broad"))
          for n in LEVELS}
LABELS.update(equal="P27 equal weight", passive="Hold 80/20")
LABELS["spy_80"] = "SPY · 80% (monthly)"


def _capture(ratio):
    return _pct(ratio) if ratio is not None else "Unavailable"


def _pairs(accounts):
    rows = []
    for level in LEVELS:
        spy, broad = accounts[f"spy_{level}"], accounts[f"broad_{level}"]

        def gap(field):
            if spy[field] is None or broad[field] is None:
                return "Unavailable"
            return _pp(D(spy[field]) - D(broad[field]), signed=True)

        wealth = D(spy["ending_wealth_usd"]) - D(broad["ending_wealth_usd"])
        rows.append((f"{level}%", _signed_cash(wealth), gap("max_drawdown"),
                     gap("upside_capture"), gap("downside_capture")))
    return _table("Matched equity weights", ["Equity", "Wealth", "Max drawdown", "Up capture", "Down capture"], rows)


def _case(case, targets):
    cost = case["cost_bp"]
    entries, returns, losses = {}, [], []
    for key, label in LABELS.items():
        a = case["accounts"][key]
        allocation = " · ".join(f"{s} {_pct(w)}" for s, w in sorted(targets[key].items()) if D(w) > 0)
        gap, relief = _signed_cash(D(a["wealth_gap_usd"])), _pp(D(a["drawdown_relief"]), signed=True)
        up, down = _capture(a["upside_capture"]), _capture(a["downside_capture"])
        wealth, loss = _money(a["ending_wealth_usd"]), _pct(a["max_drawdown"])
        entries[key] = dict(label=label, x=float(D(a["max_drawdown"]) * 100), y=float(a["ending_wealth_usd"]),
                            allocation=allocation, wealth=wealth, loss=loss, gap=gap, relief=relief, up=up, down=down)
        returns.append((label, wealth, _pct(a["cagr"]), loss, up, down, _pct(a["volatility"]),
                        _money(a["cost_usd"]), _pct(a["turnover"])))
        losses.append((label, *(_pct(s["total_return"]) + " / " + _pct(s["max_drawdown"]) for s in a["stress"]),
                       _pct(a["worst_rolling_return"]), a["worst_rolling_through"], a["trough"] or "—",
                       a["recovery"] or ("Pending" if a["trough"] else "—")))
    comparison = _table("Portfolio comparison", ["Portfolio", "Wealth", "CAGR", "Max drawdown", "Up capture",
                        "Down capture", "Volatility", "Costs", "Turnover"], returns)
    stress = _table("Stress periods", ["Portfolio", "2020 Q1", "2022", "2025 Q2", "Worst 252", "Ending",
                    "Drawdown trough", "Recovery"], losses)
    return entries, f"""<div data-cost="{cost}" hidden>
    <section><h2>All portfolios · {cost} bp per traded dollar</h2>{comparison}
    <p class="caption">The monthly benchmark had {case["up_months"]} up, {case["down_months"]} down
    and {case["flat_months"]} flat months. Capture divides the sum of portfolio returns in each group
    by the benchmark’s sum. Below 100% on the downside means smaller average losses.
    A negative downside value indicates an average gain in those months.</p></section>
    <section><h2>SPY minus Broad at the same equity weight</h2>
    <p>Each row holds BIL and the six diversifiers constant. Positive wealth means SPY finished ahead.
    Negative drawdown means a smaller loss for SPY. Rate differences are in percentage points.</p>
    {_pairs(case["accounts"])}</section>
    <section><h2>Stress and recovery</h2>
    <p>Each stress column shows return / maximum drawdown. Worst 252 is the lowest rolling 252-session return.
    The last two dates refer to the deepest full-period loss and recovery of its prior peak.</p>{stress}
    </section></div>"""


def render(packet):
    body = packet["result"]
    verify(body["targets"])
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and [case["cost_bp"] for case in body["cases"]] == [5, 15]
            and all(set(c["accounts"]) == set(LABELS) for c in body["cases"]), "Incomplete P28 results")
    screen = body["screen"]
    hashes = [("P28 result", digest(json_bytes(packet))), ("P28 plan", packet["plan_sha256"]),
              ("P27 result", body["multi_sha256"]), ("ETF pin", screen["inputs"]["bundle_sha256"])]
    data, sections = {}, []
    with localcontext(prec=65):
        for case in body["cases"]:
            data[case["cost_bp"]], html = _case(case, body["targets"])
            sections.append(html)
            hashes.extend((f"{case['cost_bp']} bp · {v}", case["accounts"][k]["ledger_sha256"])
                          for k, v in LABELS.items())
    options = "".join(f'<option value="{k}">{v}</option>' for k, v in LABELS.items())
    source = Path(__file__).parent
    script = (source / "equity_report.js").read_text()
    signature = b64encode(sha256(script.encode()).digest()).decode()
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    style = (source / "explore_workspace.css").read_text()
    records = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    notes = [f"{k} · {w}" for k, row in sorted(screen["instruments"].items()) for w in row["warnings"]]
    warnings = "".join(f"<li>{escape(w)}</li>" for w in screen["limitations"] + notes)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{signature}'; base-uri 'none'; form-action 'none'"><title>Equity mix · QuantLab</title>
    <style>{style}
    section{{margin-bottom:16px}}p{{max-width:920px}}.metrics{{margin-top:12px}}
    th,td{{padding:10px 8px}}tbody tr:first-child td{{font:inherit}}
    .filters,.legend{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}}
    label{{flex:1;min-width:210px;font-weight:600}}
    select{{font:inherit;display:block;margin-top:5px;border-radius:8px;padding:10px;width:100%;
    color:var(--ink);background:var(--paper);border:1px solid var(--line)}}
    #plot{{width:100%;height:292px;display:block}}#plot text{{fill:var(--dim);font-size:11px}}
    #plot circle{{cursor:pointer}}.legend{{font-weight:650;color:var(--dim)}}
    .legend span:first-child{{color:var(--a)}}.legend span:nth-child(2){{color:var(--b)}}
    .measures{{display:grid;grid-template-columns:1fr 1fr;gap:16px 6px;margin:20px 0;color:var(--dim)}}
    .measures b{{display:block;font-size:20px;color:var(--ink);overflow-wrap:anywhere}}
    .caption{{color:var(--dim);font-size:14px}}details{{margin-top:12px}}
    @media(max-width:1000px){{th,td{{padding:9px 5px}}tr th:first-child{{position:sticky;left:0;background:var(--paper)}}}}
    @media(max-width:420px){{.measures b{{font-size:16px}}.measures{{font-size:13px}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Equity mix</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2020–2025<span>12 ETFs · Two cost levels · Previously seen history</span></div>
    <h1>How much growth came with more equity?</h1>
    <p class="intro">Choose an equity weight and compare it with monthly 80% SPY and 20% BIL.
    Each account starts at $10,000. The percentage in the name is the equity share of the whole account.</p>
    <div class="filters"><label>Portfolio<select id="model">{options}</select></label>
    <label>Trading cost<select id="cost"><option value="5">5 basis points</option>
    <option value="15">15 basis points</option></select></label></div>
    <div class="grid"><section><h2>Ending wealth versus maximum loss</h2>
    <div class="legend"><span>● SPY</span><span>● Broad</span><span>● Equal and hold</span></div>
    <svg id="plot" role="img" aria-label="Ending wealth by maximum portfolio drawdown"></svg>
    <p class="caption">Higher means more wealth. Farther left means a smaller drawdown.
    The ring marks your selection. Both cost settings use the same scale.</p></section>
    <section aria-live="polite"><h2 id="selected">Selected portfolio</h2><div class="measures">
    <div>Ending wealth<b id="wealth"></b></div><div>Max drawdown<b id="loss"></b></div>
    <div>Wealth gap<b id="gap"></b></div><div>Drawdown relief<b id="relief"></b></div>
    <div>Up capture<b id="up"></b></div><div>Down capture<b id="down"></b></div></div>
    <p class="caption">Positive gaps favor the selection versus monthly 80/20.</p>
    <h3>Starting weights</h3><p id="allocation"></p></section></div>
    {''.join(sections)}
    <section><h2>What changes between portfolios?</h2>
    <p>SPY holds the equity allocation in one fund. Broad splits it equally across SPY, IWM, EFA, EEM
    and VNQ, including real estate equities. Both reserve 20% for BIL and spread the remaining allocation
    equally across AGG, TLT, TIP, LQD, GLD and DBC.</p>
    <p>P27 equal weight divides 80% across all eleven funds other than BIL. Hold 80/20 buys SPY and
    BIL once. All other portfolios reset at each month’s first trading close.
    Rounding can affect displayed weights.</p>
    <p>Previously seen dates, surviving ETFs and overlapping exposures limit the conclusions.
    No trading or prospective approval follows.</p>
    <details><summary>{len(notes)} warnings and receipt hashes</summary><ul>{warnings}</ul><dl>{records}</dl>
    </details></section></main><script type="application/json" id="values">{payload}</script>
    <script>{script}</script></body></html>"""
