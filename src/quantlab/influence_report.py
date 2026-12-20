"""Offline P49 comparison of episode reversions and omitted trades."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.general_gaps import FULL, _periods
from quantlab.historian import require


def summary(case):
    base = _periods(case["baseline"])[FULL]["cagr"]
    monthly = _periods(case["monthly"])[FULL]["cagr"]
    omitted = case["omissions"]
    require(omitted, "Missing P49 omissions")
    for row in omitted.values():
        require(D(row["cagr"]).is_finite() and D(row["cagr"]) > -1
                and 0 <= D(row["max_drawdown"]) <= 1, "Invalid P49 omission")
    gaps = {day:100*(D(r["cagr"])-monthly) for day,r in omitted.items()}
    low, high = min(gaps, key=gaps.get), max(gaps, key=gaps.get)
    wins = sum(v > D("1e-8") for v in gaps.values())
    return (f"{100*(base-monthly):+.3f}",f"{wins} / {len(gaps)}",
            f"{gaps[low]:+.3f}", low, f"{gaps[high]:+.3f}", high)


def render(packet):
    body = packet["result"]
    p, groups = body["policy"], body["groups"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is p["other_decisions_fixed"] is p["keep_warmup"] is True
            and p["threshold_pct"] == 20 and p["order_cost_bp"] == 5 and p["lags"] == [0,1,5]
            and (p["start"],p["end"]) == (2011,2025) and groups.keys() == {"bonds","global"},
            "Unexpected P49 scope")
    influence, episodes, attribution = [], [], []
    for group in ("bonds","global"):
        require(groups[group].keys() == {"0","1","5"}, "Incomplete delay grid")
        for lag in ("0","1","5"):
            case = groups[group][lag]
            influence.append((group.title(),lag,*summary(case)))
            base = _periods(case["baseline"])[FULL]
            control = _periods(case["monthly"])[FULL]
            for e in case["episodes"]:
                alt = _periods(e["account"])[FULL]
                label = f'{group.title()} · {lag}'
                period = e["start"] + " to " + e["end"]
                episodes.append((label,period,f'{100*(base["cagr"]-control["cagr"]):+.4f}',
                                 f'{100*(alt["cagr"]-control["cagr"]):+.4f}',
                                 f'{100*(base["cagr"]-alt["cagr"]):+.4f}'))
                a = e["attribution"]
                gross,cost,net = [D(a[k]) for k in ("gross_log_bp","cost_log_bp","net_log_bp")]
                require(abs(gross+cost-net) < D("1e-6"), "Unbalanced attribution")
                attribution.append((label,period,f"{gross:+.3f}",f"{cost:+.3f}",f"{net:+.3f}"))
    table = _table("Omissions", ["Basket","Lag","Original","Ahead","Lowest","Skipped date","Highest","Skipped date"], influence)
    effects = _table("Episodes", ["Basket · lag","Decisions","Original","Reverted","Effect"], episodes)
    parts = _table("Attribution", ["Basket · lag","Decisions","Before costs","Cost effect","Net"], attribution)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Reset influence · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Reset influence</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two baskets</span></div>
    <h1>How much does one reset matter?</h1>
    <p>Growth gaps compare the 20% threshold rule with monthly resets at the same lag in trading sessions.
    Positive values favor the threshold. Gaps are annualized percentage points over 2011–2025.</p>
    <h2>Restore one episode</h2>
    <p>Replace changed decisions with the original schedule until the next shared reset.
    Effect is the original P48 gap minus the reverted gap. The dates mark decisions, not fills.</p>{effects}
    <h2>Skip one reset</h2>
    <p>Each test omits one selected reset and leaves every later decision unchanged.
    Ahead counts omissions with a positive growth gap beyond numerical tolerance.
    The lowest and highest gaps show the range across tests.</p>{table}
    <h2>Where the difference came from</h2>
    <p>Cumulative log return differences in basis points compare P48 with each reverted episode.
    Cost effects include a modeled 5 bp per dollar traded. All paths retain the 2008–2010 warmup.
    These retrospective tests reuse the same history and cannot establish future performance.</p>{parts}
    <p>P48 <code>{escape(p["feedback_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
