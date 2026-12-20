"""P43 offline comparison of pooled portfolios."""
from html import escape
from decimal import Decimal as D
from pathlib import Path

from quantlab import explore_fees as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require


LABELS = dict(monthly="Monthly mix", selective="20% threshold", agg="AGG 80%",
              equal="Equal 80%", fixed="Equal 70%")


def render(packet):
    body = packet["result"]
    p = body["policy"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is True and p["fees"] == list(study.FEES) and p["names"] == list(LABELS)
            and p["passive"] == "quarterly" and p["cost_basis"] == "assumed_bp_per_dollar_traded"
            and (p["start"],p["end"]) == (2011,2025) and set(body["groups"]) == {"bonds"},
            "Changed P43 assumptions")
    group = body["groups"]["bonds"]
    accounts, trades = group["accounts"], group["trades"]
    require(group["comparisons"] == study.decompose(accounts), "Changed fee comparison")
    symbols = sorted(["BIL", *study.explore_bond_check.FUNDS])
    panels = []
    for fee in map(str,study.FEES):
        rows, gaps, tickets = [], [], []
        for name,label in LABELS.items():
            a = accounts[name][fee]
            period = a["periods"]["2011–2025"]
            t = trades[name][fee]
            amounts = t["by_symbol"]
            gross = D(t["traded"])
            maximum = D(t["max_ticket"])
            require(D(a["mean_bil"]).is_finite() and 0 <= D(a["mean_bil"]) <= 1, "Invalid BIL weight")
            require(set(amounts) == set(symbols) and all(D(v) >= 0 for v in amounts.values())
                    and maximum.is_finite() and 0 <= maximum <= gross and type(t["tickets"]) is int
                    and 0 <= t["tickets"] <= (180 if name in ("monthly","selective") else 60)*len(symbols)
                    and gross <= maximum*t["tickets"] + D("1e-12")
                    and (t["tickets"] == 0) == (maximum == 0)
                    and abs(sum(map(D,amounts.values())) - gross) < D("1e-12")
                    and abs(gross*D(fee)/10000-D(a["cost_usd"])) < D("1e-12"), "Changed trade totals")
            rows.append((label,_pct(period["cagr"]),_pct(period["max_drawdown"]),_pct(a["mean_bil"]),
                         _money(gross),_money(a["cost_usd"]),t["tickets"],_money(t["max_ticket"])))
            if name != "selective":
                g = group["comparisons"][fee][name]
                gaps.append((label, *(_pp(g[k],True) for k in ("gross","cost_effect","growth","relief")),
                             g["growth_wins"],g["loss_wins"]))
        for ticker in symbols:
            tickets.append((ticker, *(_money(trades[n][fee]["by_symbol"][ticker]) for n in LABELS)))
        metrics = _table("Costs "+fee, ["Portfolio","CAGR","Max loss","Avg BIL","Traded","Costs","Orders","Largest"],rows)
        diff = _table("Gaps "+fee, ["Control","Before costs","Cost effect","Net gap","Loss relief",
                                     "Growth wins","Loss wins"],gaps)
        detail = _table("Trades "+fee, ["ETF", *LABELS.values()],tickets)
        panels.append(f"<section><h2>{fee} bp per dollar traded</h2>{metrics}"
                      f"<details><summary>20% threshold versus each alternative</summary>{diff}</details>"
                      f"<details><summary>Dollar volume by ETF</summary>{detail}</details></section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Trading cost sensitivity · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Trading cost sensitivity</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>0–30 bp</span></div>
    <h1>How much does trading cost explain?</h1>
    <p>Compare monthly resets with a 20% threshold. Quarterly controls put 80% in AGG or
    split 80% or 70% equally across nine bond ETFs. Each holds the balance in BIL.
    Average BIL can differ as holdings drift.</p>
    <p>Each scenario assumes a flat charge on buys and sells. Historical quotes and broker fills
    are unavailable in this dataset. Orders count net trades per ETF and close. Totals cover
    2011–2025 on accounts started with $10,000 in 2008.</p>
    <p>Before-cost growth gap plus the difference in cost drag equals the net annualized gap.
    Positive gaps favor the threshold. Wins count strict improvements in five three-year windows.
    These retrospective comparisons reuse previously examined history.</p>
    {"".join(panels)}
    <p>P42 <code>{escape(p["bond_check_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
