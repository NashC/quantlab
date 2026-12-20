"""P47.5 Offline comparison of paired execution delays."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.explore_delay import LAGS, PAIRS
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.lag_periods import compare
from quantlab.quote_plan_report import NAMES


def gap(row):
    return (f'{D(row["growth_pp"]):+.3f}', f'{D(row["loss_pp"]):+.3f}',
            f'{D(row["cost_usd"]):+.2f}', f'{row["wins"]} / {row["windows"]}')


def render(packet):
    body = packet["result"]
    p, accounts = body["policy"], body["accounts"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is p["hold_decisions_fixed"] is True and p["order_cost_bp"] == 5
            and (p["start"], p["end"]) == (2011, 2025) and p["lags"] == list(LAGS)
            and accounts.keys() == body["changes"].keys() == NAMES.keys()
            and body["edges"].keys() == PAIRS.keys(), "Unexpected P47 scope")
    pairs, sensitivity, results = [], [], []
    for group,(rule,monthly) in PAIRS.items():
        require(body["edges"][group].keys() == {"0","1","5"}, "Missing paired delay")
        for k in ("0","1","5"):
            expected = compare(accounts[monthly][k], accounts[rule][k])
            require(expected == body["edges"][group][k], "Changed paired result")
            pairs.append((group.title(), k, *gap(expected)))
    for name,label in NAMES.items():
        cases = accounts[name]
        require(cases.keys() == {"0","1","5"} and body["changes"][name].keys() == {"1","5"},
                "Missing portfolio delay")
        for k in ("0","1","5"):
            a = cases[k]
            period = a["periods"]["2011–2025"]
            results.append((label,k,f'{D(period["cagr"]):.3%}',f'{D(period["max_drawdown"]):.3%}',
                            f'{D(a["cost_usd"]):,.2f}'))
            if k != "0":
                expected = compare(cases["0"], a)
                require(expected == body["changes"][name][k], "Changed delay comparison")
                sensitivity.append((label,k,*gap(expected)))
    columns = ["Lag", "Growth Δ pp", "Drawdown Δ pp", "Cost Δ USD", "Wins"]
    edge = _table("Threshold", ["Basket", *columns], pairs)
    delta = _table("Sensitivity", ["Portfolio", *columns], sensitivity)
    levels = _table("Results", ["Portfolio","Lag","Growth","Drawdown","Cost USD"], results)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Execution delay · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Execution delay</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Seven portfolios</span></div>
    <h1>What changes when trades execute later?</h1>
    <p>Each portfolio trades at its scheduled close or waits one or five trading sessions.
    We keep the original targets and reset decisions fixed. The initial 2008 entry stays in place.
    Existing holdings earn returns up to the actual trade.</p>
    <h2>20% threshold compared with monthly resets</h2>
    <p>Both strategies face the same delay. Positive growth favors the threshold.
    Positive drawdown means a deeper loss. Changes are in percentage points (pp).
    Wins count higher growth in five consecutive three-year periods.</p>{edge}
    <h2>Effect of waiting</h2>
    <p>Each row compares the delayed portfolio with its own scheduled execution.</p>{delta}
    <h2>Annualized growth, maximum drawdown and total costs</h2>
    <p>Accounts start at $10,000 in 2008. Scoring runs from 2011 through 2025.
    Costs assume 5 bp per dollar bought or sold. The simulation uses historical closing marks.
    It cannot establish actual fills or how future trading decisions would change.</p>{levels}
    <p>P45 <code>{escape(p["quote_plan_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
