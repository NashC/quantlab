"""Offline P30 report. Only the comparison and display settings are interactive."""

from base64 import b64encode
from decimal import Context, Decimal as D, localcontext
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from quantlab import dynamic_walk as walk
from quantlab.codec import digest, json_bytes
from quantlab.equity_report import _capture
from quantlab.forecast_report import _money, _pct, _pp, _table
from quantlab.historian import require
from quantlab.history_report import PERIODS

LABELS = {"trend_126": "Trend · 126", "trend_63": "Trend · 63",
          "volatility_63": "Volatility · 63", "volatility_21": "Volatility · 21",
          "relative_126": "Relative · 126", "relative_63": "Relative · 63",
          "spy_80": "Monthly 80/20", "spy_60": "SPY 60% diversified", "equal": "Equal weight",
          "passive": "Hold 80/20", "bills_40": "SPY 60% / BIL 40%"}


def _case(case):
    accounts = case["accounts"]
    require(accounts.keys() == LABELS.keys() and all(
        [p["name"] for p in a["periods"]] == PERIODS[1:]
        and [s["name"] for s in a["stress"]] == ["2008", "2020 Q1", "2022", "2025 Q2"]
        for a in accounts.values()), "Incomplete P30 report")
    rows, stress, data = [], [], {}
    for name, label in LABELS.items():
        a = accounts[name]
        rows.append((label, _money(a["ending_wealth_usd"]), _pct(a["cagr"]), _pct(a["max_drawdown"]),
                     _pct(a["mean_spy"]), _pct(a["mean_bil"]), _money(a["cost_usd"]), _pct(a["turnover"]),
                     _capture(a["upside_capture"]), _capture(a["downside_capture"])))
        stress.append((label, *(_pct(s["total_return"]) for s in a["stress"]), _pct(a["worst_rolling_return"]),
                       a["trough"] or "—", a["recovery"] or "Pending"))
        data[name] = dict(label=label, wealth=_money(a["ending_wealth_usd"]), cagr=_pct(a["cagr"]),
                          loss=_pct(a["max_drawdown"]), cost=_money(a["cost_usd"]),
                          years=[[p["name"], float(p["total_return"]), float(p["max_drawdown"])]
                                 for p in a["periods"]])
    full = _table("Strategy results", ["Portfolio", "Wealth", "CAGR", "Drawdown", "Avg SPY", "Avg BIL",
                  "Costs", "Turnover", "Up capture", "Down capture"], rows)
    events = _table("Stress returns", ["Portfolio", "2008", "2020 Q1", "2022", "2025 Q2", "Worst 252",
                    "Trough", "Recovery"], stress)
    sensitivity = []
    for rule, (first, second) in walk.RULES.items():
        a, b = (accounts[f"{rule}_{n}"] for n in (first, second))
        sensitivity.append((rule.title(), f"{first} → {second}", _pp(D(b["cagr"]) - D(a["cagr"]), True),
                            _pp(D(a["max_drawdown"]) - D(b["max_drawdown"]), True),
                            _pp(D(b["turnover"]) - D(a["turnover"]), True)))
    changes = _table("Sensitivity", ["Rule", "Sessions", "CAGR change", "Drawdown relief", "Turnover change"],
                     sensitivity)
    return data, f"""<div data-cost="{case['cost_bp']}" hidden>
    <section><h2>All portfolios · {case['cost_bp']} bp per traded dollar</h2>{full}
    <p>Exposure averages use positions held over each daily interval. Turnover includes all purchases
    and sales over 18 years. Capture compares monthly returns with monthly 80/20 in its
    {case['up_months']} rising and {case['down_months']} falling months.</p></section>
    <section><h2>Did shorter lookbacks change the result?</h2>
    <p>Each change compares the shorter variant with the primary setting. Positive relief means a smaller drawdown.</p>
    {changes}</section><section><h2>Stress returns and recovery</h2>{events}
    <p>Worst 252 shows the lowest rolling 252-session return. Dates refer to the full account’s deepest loss
    and the first close back at its previous peak.</p></section></div>"""


def render(packet):
    body = packet["result"]
    screen = body["signal_screen"]
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and screen["state"] == body["score_screen"]["state"] == "READY"
            and [c["cost_bp"] for c in body["cases"]] == [5, 15] and len(body["decisions"]) == 216,
            "Incomplete dynamic comparison")
    cases, blocks = {}, []
    with localcontext(Context(prec=70)):
        for case in body["cases"]:
            cases[case["cost_bp"]], block = _case(case)
            blocks.append(block)
    records = [("P30 result", digest(json_bytes(packet))), ("Plan", packet["plan_sha256"]),
               ("P29 result", body["history_sha256"]), ("Pin", screen["inputs"]["bundle_sha256"])]
    records.extend((f"{c['cost_bp']} bp · {label}", c["accounts"][k]["ledger_sha256"])
                   for c in body["cases"] for k, label in LABELS.items())
    notes = {f"{k} · {w}" for src in (screen, body["score_screen"])
             for k, row in src["instruments"].items() for w in row["warnings"]}
    warnings = "".join(f"<li>{escape(w)}</li>" for w in sorted(notes.union(screen["limitations"])))
    hashes = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in records)
    options = "".join(f'<option value="{key}">{label}</option>' for key, label in LABELS.items())
    benchmarks = "".join(f'<option value="{key}">{LABELS[key]}</option>' for key in walk.controls())
    payload = json.dumps(cases, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    script = Path(__file__).with_suffix(".js").read_text()
    signature = b64encode(sha256(script.encode()).digest()).decode()
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    script-src 'sha256-{signature}'; base-uri 'none'; form-action 'none'"><title>Dynamic strategies · QuantLab</title>
    <style>{style}
    .filters{{display:flex;flex-wrap:wrap;gap:14px;margin:16px 0}} label{{font-weight:650;flex:1;min-width:190px}}
    select{{font:inherit;display:block;margin-top:5px;width:100%;padding:9px;border:1px solid var(--line);
    color:var(--ink);background:var(--paper);border-radius:8px}}
    section{{margin-bottom:18px}}p{{max-width:870px;color:var(--dim)}}th,td{{padding:10px 7px}}
    .metrics{{margin:14px 0}}tbody tr:first-child td{{font:inherit}}tbody th{{position:sticky;left:0;background:var(--paper)}}
    #bars{{display:grid;gap:4px;margin-top:16px}}.year{{display:grid;grid-template-columns:46px 1fr 98px;
    gap:7px;align-items:center;font-size:13px}}.year span:last-child{{text-align:right}}
    .track{{position:relative;height:16px;background:linear-gradient(90deg,transparent 49.8%,var(--line) 49.8% 50.2%,transparent 50.2%)}}
    .track b{{position:absolute;height:12px;top:2px;border-radius:2px}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Monthly strategies</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2008–2025<span>12 ETFs · 216 prior-close decisions · $10,000 per account</span></div>
    <h1>Did changing the allocation reduce losses?</h1>
    <p class="intro">Compare three rules and their shorter lookbacks against fixed allocations. Each signal uses
    the last close of the month and trades at the next close. The first signal uses 2007 history.</p>
    <div class="filters"><label>Portfolio<select id="model">{options}</select></label>
    <label>Compare with<select id="base">{benchmarks}</select></label>
    <label>Trading cost<select id="cost"><option value="5">5 basis points</option>
    <option value="15">15 basis points</option></select></label></div>
    <div class="grid"><section><h2>Annual return difference</h2><p id="caption" aria-live="polite"></p>
    <div id="bars"></div></section><section><h2>Growth and losses</h2>
    <div id="comparison" class="metrics" role="region" tabindex="0" aria-label="Selected comparison"></div>
    <p>Each subperiod shows cumulative returns and maximum drawdowns starting at the preceding close.
    Holdings continue across years. A lower drawdown may reflect more time in bills.</p>
    <h3>What changes?</h3><p>Trend holds 80% SPY after a positive trailing return and moves to BIL otherwise.
    Volatility sizes SPY for a 10% annualized risk target, capped at 80%. Both hold the balance in BIL.</p>
    <p>Relative momentum holds the four strongest non-bill funds at 20% each plus 20% BIL.
    The number beside each rule is its lookback in trading sessions.</p></section></div>
    {''.join(blocks)}
    <section><h2>What the comparison covers</h2><p>Monthly 80/20 and Hold 80/20 use SPY and BIL.
    SPY 60% diversified adds 20% in equal parts AGG, TLT, TIP, LQD, GLD and DBC to 60% SPY and 20% BIL.
    Equal weight divides 80% across all eleven other ETFs. Only Hold 80/20 skips monthly resets.</p>
    <p>Repeatedly reviewed history, surviving funds and one provider limit the evidence.
    Results include entry and rebalancing costs, with no taxes or terminal sale.
    The 2007 data serves only to initialize signals. No strategy is approved for live use.</p>
    <details><summary>Warnings and receipt hashes</summary><ul>{warnings}</ul><dl>{hashes}</dl></details>
    </section></main><script type="application/json" id="values">{payload}</script><script>{script}</script></body></html>"""
