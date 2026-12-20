"""P42 offline comparison of pooled portfolios."""
from html import escape
from decimal import Decimal as D
from pathlib import Path

from quantlab import friction_gaps, explore_bond_check as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require


def _difference(value):
    # Preserve raw receipts. Compounding 50-digit ledger returns can leave
    # rounding residue when otherwise identical drawdowns cancel.
    number = D(value)
    require(number.is_finite(), "Invalid sensitivity difference")
    return D(0) if abs(number) < D("1e-30") else number


def render(packet):
    body = packet["result"]
    p = body["policy"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is True and p["funds"] == list(study.FUNDS)
            and p["fees"] == list(study.FEES) and p["bands"] == [0,20]
            and p["regime"] == "prior_63_sessions_TLT_above_BIL"
            and (p["start"],p["end"]) == (2011,2025) and set(body["groups"]) == {"bonds"},
            "Changed bond study scope")
    group = body["groups"]["bonds"]
    require(set(group["omissions"]) == set(study.FUNDS), "Incomplete fund omissions")
    panels = []
    for fee in map(str,study.FEES):
        full = group["full"]["fees"][fee]
        rows = []
        for name, case in [("All funds",group["full"]), *((k,group["omissions"][k]) for k in study.FUNDS)]:
            account = case["fees"][fee]
            gap = account["gap"]
            require(gap == friction_gaps._compare(account["monthly"],account["selective"]),
                    "Changed bond gap")
            monthly, selective = (account[k]["periods"]["2011–2025"] for k in ("monthly","selective"))
            rows.append((name, _pct(monthly["cagr"]), _pct(selective["cagr"]), _pp(_difference(gap["growth"]),True),
                         _pct(monthly["max_drawdown"]), _pct(selective["max_drawdown"]), _pp(_difference(gap["relief"]),True),
                         _money(gap["cost_saved"])))
        funds = _table("Funds "+fee, ["Omitted","Monthly CAGR","20% CAGR","Growth gap","Monthly loss",
                                       "20% loss","Loss relief","Costs saved"], rows)
        years = full["years"]
        require(set(years) == {str(y) for y in range(2011,2026)}, "Incomplete year omissions")
        def count(items, metric):
            return sum(_difference(v[metric]) > 0 for v in items)
        gaps = [v["fees"][fee]["gap"] for v in group["omissions"].values()]
        summary = (f"Growth improved in {count(gaps,'growth')} of 9 fund omissions and "
                   f"{count(years.values(),'growth')} of 15 year omissions. Maximum loss fell in "
                   f"{count(gaps,'relief')} and {count(years.values(),'relief')}, respectively.")
        annual = _table("Years "+fee, ["Year removed","Growth gap","Loss relief"],
                        [(y,_pp(_difference(years[y]["growth"]),True),_pp(_difference(years[y]["relief"]),True)) for y in sorted(years)])
        regimes = full["regimes"]
        require(set(regimes) == {"leading","lagging"} and sum(r["months"] for r in regimes.values()) == 180
                and all(type(r["wins"]) is type(r["months"]) is int and 0 <= r["wins"] <= r["months"]
                        and D(r["gap"]).is_finite() for r in regimes.values()), "Changed regime counts")
        timing = _table("Regimes "+fee, ["Prior 63 sessions","Months","20% wins","Log points"],
                        [(label,regimes[k]["months"],regimes[k]["wins"],f'{100*D(regimes[k]["gap"]):+.2f}')
                         for k,label in (("leading","TLT beat BIL"),("lagging","TLT tied or lagged BIL"))])
        panels.append(f"<section><h2>{fee} bp per dollar traded</h2><p>{summary}</p>{funds}"
                      f"<details><summary>Remove one year of returns</summary>{annual}</details>"
                      f"<details><summary>Long bonds versus bills</summary>{timing}</details></section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Bond sensitivity · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Bond sensitivity</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>5 · 15 · 30 bp</span></div>
    <h1>How robust is the 20% threshold?</h1>
    <p>Compare a full monthly reset with trading only when at least 20% of the portfolio would move.
    Positive gaps favor the threshold. Each fund omission rebuilds all four strategies from eight
    remaining funds and BIL. Costs accumulate from 2011 on accounts opened with $10,000 in 2008.</p>
    <p>Year omissions join the remaining daily returns without changing earlier decisions.
    Market groups use TLT performance relative to BIL through the previous close. Log points sum
    the monthly differences in log returns multiplied by 100.</p>
    {"".join(panels)}
    <p>These overlapping comparisons reuse the history that motivated the threshold.
    Differences below 10<sup>−30</sup> in absolute fractional units count as ties.
    Counts measure sensitivity and cannot establish statistical significance.</p>
    <p>P41 <code>{escape(p["bands_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
