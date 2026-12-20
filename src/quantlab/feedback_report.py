"""P48.5 Offline threshold decisions and paired performance differences."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.explore_delay import LAGS, PAIRS
from quantlab.feedback_effects import compare
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.general_gaps import WINDOWS


def gap(row, base, revised):
    from fractions import Fraction as F
    # Use the same absolute numerical tolerance as the ledger audit at unit scale.
    tolerance = F("1e-40")
    differences = [F(revised["periods"][w]["cagr"])-F(base["periods"][w]["cagr"]) for w in WINDOWS]
    wins = sum(x > tolerance for x in differences)
    losses = sum(x < -tolerance for x in differences)
    ties = len(differences) - wins - losses

    def pp(value):
        return "0.000" if abs(F(value)) <= 100*tolerance else f"{D(value):+.3f}"

    return (pp(row["growth_pp"]), pp(row["loss_pp"]), f'{D(row["cost_usd"]):+.2f}',
            f"{wins} / {ties} / {losses}")


def render(packet):
    body = packet["result"]
    p, groups = body["policy"], body["groups"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is True and p["threshold_pct"] == 20 and p["order_cost_bp"] == 5
            and p["decision_basis"] == "previous_close" and p["lags"] == list(LAGS)
            and (p["start"],p["end"]) == (2011,2025) and groups.keys() == PAIRS.keys(),
            "Unexpected P48 scope")
    changes, levels, fixed, monthly = [], [], [], []
    for group in PAIRS:
        source = groups[group]
        frozen = set(source["frozen"])
        require(sorted(frozen) == source["frozen"] and source["cases"].keys() == {"0","1","5"},
                "Missing P48 schedule")
        for lag in LAGS:
            case = source["cases"][str(lag)]
            selected = set(case["decisions"])
            a = case["account"]
            require(sorted(selected) == case["decisions"] and (lag or selected == frozen)
                    and ((selected == frozen) == (a == case["fixed"])), "Inconsistent P48 decisions")
            effects = compare(frozen, selected, case["fixed"], a, case["monthly"])
            require(effects == case["effects"], "Changed P48 effects")
            label = group.title()
            changes.append((label, lag, effects["frozen_count"], effects["revised_count"],
                            len(effects["added"]), len(effects["skipped"]), effects["warmup_changes"]))
            period = a["periods"]["2011–2025"]
            levels.append((label,lag,f'{D(period["cagr"]):.3%}', f'{D(period["max_drawdown"]):.3%}',
                           f'{D(a["cost_usd"]):,.2f}'))
            fixed.append((label, lag, *gap(effects["vs_frozen"], case["fixed"], a)))
            monthly.append((label, lag, *gap(effects["vs_monthly"], case["monthly"], a)))
    cols = ["Basket","Lag","Growth Δ pp","Drawdown Δ pp","Cost Δ USD","Wins / ties / losses"]
    edges = _table("Monthly", cols, monthly)
    delta = _table("Fixed", cols, fixed)
    activity = _table("Decisions", ["Basket","Lag","Fixed","Revised","Added","Skipped","Warmup changes"], changes)
    results = _table("Results", ["Basket","Lag","Growth","Drawdown","Cost USD"], levels)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Threshold decisions · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Threshold decisions</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two baskets</span></div>
    <h1>Do delayed fills change the next reset?</h1>
    <p>Before each monthly decision the rule compares the target with holdings at the previous close.
    At 20% drift or more it resets the whole account. Lag counts trading sessions after the
    scheduled close. The initial 2008 entry stays fixed.</p>
    <h2>Recalculated threshold versus monthly resets</h2>
    <p>Both accounts face the same delay. Positive growth favors the threshold.
    Positive drawdown means a deeper loss. Changes are in percentage points (pp).
    The last column compares growth across five three-year windows.
    Annualized return differences within 10<sup>−40</sup> count as numerical ties.</p>{edges}
    <h2>Which decisions changed?</h2>
    <p>Counts compare decisions in 2011–2025 with the original schedule.
    Warmup changes in 2008–2010 appear separately. They can change the opening balance
    and dollar charges even when subsequent percentage returns coincide. Added and skipped decisions can offset each other.</p>{activity}
    <h2>Effect of updating decisions</h2>
    <p>These differences compare the recalculated rule with the frozen threshold schedule at the same delay.</p>{delta}
    <h2>Recalculated accounts</h2>
    <p>Annualized growth, maximum drawdown and cumulative charges use continuous accounts starting at
    $10,000 in 2008. Costs assume 5 bp per dollar traded. Fills use historical closes and remain hypothetical.</p>{results}
    <p>P47 <code>{escape(p["delay_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
