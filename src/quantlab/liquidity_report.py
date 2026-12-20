"""P44 offline comparison of pooled portfolios."""
from html import escape
from decimal import Decimal as D
from pathlib import Path

from quantlab import liquidity_volume
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require


LABELS = dict(monthly="Monthly mix", selective="20% threshold", agg="AGG 80%",
              equal="Equal 80%", fixed="Equal 70%")


def render(packet):
    body = packet["result"]
    p = body["policy"]
    group = body["groups"]["bonds"]
    activity, crossings, quotes = group["activity"], group["crossings"], body["quotes"]
    symbols = liquidity_volume.SYMBOLS
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is True and p["volume_sessions"] == 20 and p["order_cost_bp"] == 5
            and (p["start"],p["end"]) == (2011,2025) and activity.keys() == LABELS.keys()
            and crossings.keys() == LABELS.keys()-{"selective"} and quotes.keys() <= set(symbols)
            and bool(quotes) == (p["quotes_sha256"] is not None), "Changed liquidity scope")
    summary, details, costs, evidence = [], [], [], []
    for name,label in LABELS.items():
        a = activity[name]
        items = a["volume"]
        require(set(items) == set(symbols) and sum(r["tickets"] for r in items.values()) == a["tickets"],
                "Changed ticket coverage")
        observed, rows = [], []
        for ticker in symbols:
            r = items[ticker]
            n, missing = r["tickets"], r["missing"]
            require(type(missing) is type(n) is int and 0 <= missing <= n
                    and (r["max_bp"] is None) == (n == missing) == (r["max_day"] is None),
                    "Invalid volume counts")
            ratio = "—"
            if n > missing:
                value = D(r["max_bp"])
                require(value.is_finite() and value > 0, "Invalid order ratio")
                observed.append((value,ticker,r["max_day"]))
                ratio = f"{value:.5f}"
            rows.append((ticker,n,missing,ratio,r["max_day"] or "—"))
        peak = max(observed) if observed else None
        summary.append((label,a["tickets"],_money(a["traded"]),sum(r["missing"] for r in items.values()),
                        peak[1] if peak else "—", f"{peak[0]:.5f}" if peak else "—"))
        table = _table(name, ["ETF","Orders","Missing","Peak bp","Date"],rows)
        details.append(f"<details><summary>{label}</summary>{table}</details>")
        if name != "selective":
            intervals = crossings[name]
            require(all(0 <= D(lo) <= D(hi) <= 30 and D(hi)-D(lo) <= D(".01")
                        for lo,hi in intervals), "Invalid crossover")
            costs.append((label,", ".join(f"{lo}–{hi}" for lo,hi in intervals) or "None detected"))
    for ticker in symbols:
        row = quotes.get(ticker)
        if row is None:
            evidence.append((ticker,0,0,"—","—"))
        else:
            require(type(row["fills"]) is type(row["quotes"]) is int
                    and 0 <= row["fills"] <= row["quotes"] and row["quotes"] > 0
                    and D(row["median_spread_bp"]).is_finite() and 0 <= D(row["median_spread_bp"]) < 20000
                    and (row["realized_bp"] is None or D(row["realized_bp"]).is_finite())
                    and (row["realized_bp"] is None) == (row["fills"] == 0), "Invalid execution sample")
            realized = "—" if not row["fills"] else f'{D(row["realized_bp"]):+.3f}'
            evidence.append((ticker,row["quotes"],row["fills"],f'{D(row["median_spread_bp"]):.3f}',realized))
    overview = _table("Activity",["Portfolio","Orders","Gross traded","Missing","Peak ETF","Peak bp"],summary)
    limits = _table("Crossovers",["Comparator","Common cost in bp"],costs)
    samples = _table("Evidence",["ETF","Quotes","Fills","Full spread bp","Fill cost bp"],evidence)
    status = "Private sample supplied" if quotes else "No quotes or fills supplied"
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Liquidity and cost evidence · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Liquidity and cost evidence</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Bond ETFs</span></div>
    <h1>How sensitive are the results to execution?</h1>
    <h2>{status}</h2>
    <p>Median full spread measures the bid–ask gap relative to midpoint. Fill cost measures
    signed one-way shortfall against midpoint plus commission, weighted by midpoint notional.
    A dash means unavailable. Samples do not change modeled portfolio returns.</p>{samples}
    <h2>Where the growth ranking changes</h2>
    <p>Compare the 20% rule with each alternative at a common assumed cost on buys and sells.
    Intervals bracket changes between tested rates of 0, 1, 5, 15 and 30 bp.
    These are historical model thresholds. Additional crossings between grid points can go undetected.</p>{limits}
    <h2>Order size relative to daily trading</h2>
    <p>Peak bp is the largest modeled order as a share of the preceding 20 sessions’ median
    daily dollar volume, in basis points. Spreads and available depth require separate observations.
    Missing counts orders without a complete volume window.</p>
    <p>Accounts start with $10,000 in 2008. Orders cover 2011–2025 at the P43 assumption of 5 bp.
    The three quarterly controls place the remaining balance in BIL.</p>{overview}
    {"".join(details)}
    <p>P43 <code>{escape(p["fees_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
