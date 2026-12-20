"""P45 offline quote coverage by portfolio and fund."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.liquidity_report import LABELS

NAMES = {**LABELS, "global_monthly": "Global monthly", "global_selective": "Global 20% threshold"}


def render(packet):
    result = packet["result"]
    p, targets, coverage = result["policy"], result["targets"], result["coverage"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p["retrospective"] is True and p["window_seconds"] == 60 and p["order_cost_bp"] == 5
            and coverage.keys() == NAMES.keys(), "Unexpected quote plan")
    from quantlab import quote_audit
    quote_audit.verify(targets, coverage, check_source=False)
    rows = []
    for name, label in NAMES.items():
        stats = coverage[name]
        count = stats["matched"]
        spread = stats["half_spread_bp"]
        require(0 <= count <= stats["tickets"] and (spread is None) == (count == 0)
                and 0 <= D(stats["covered"]) <= D(stats["gross"]) and D(stats["gross"]) > 0,
                "Invalid quote coverage")
        rows.append((label, stats["tickets"], count, f'{D(stats["covered"])/D(stats["gross"]):.2%}',
                     "—" if spread is None else f"{D(spread):.3f}"))
    summary = _table("Portfolios", ["Portfolio", "Orders", "Matched", "Gross $ covered", "Half spread bp"], rows)
    funds = []
    for symbol in sorted({t["symbol"] for t in targets}):
        subset = [t for t in targets if t["symbol"] == symbol]
        early = sum(t["session"] < "2016" for t in subset)
        funds.append((symbol, early, len(subset)-early, sum(t["quote_utc"] is not None for t in subset)))
    details = _table("Funds", ["ETF", "2011–15", "2016–25", "Matched dates"], funds)
    matched = sum(row[-1] for row in funds)
    status = "Private sample supplied" if p["quotes_sha256"] else "No quotes supplied"
    require((p["quotes_sha256"] or not matched)
            and sum(len(t["orders"]) for t in targets if t["quote_utc"]) == sum(r[2] for r in rows),
            "Inconsistent matches")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Quote coverage · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Quote coverage</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>ETF orders</span></div>
    <h1>{matched:,} of {len(targets):,} ETF dates matched</h1>
    <p>{status}. Each ETF needs one observation per trading date, even across multiple portfolios.
    The list covers {len(funds)} ETFs and {len({t["session"] for t in targets})} sessions.</p>
    <h2>Coverage by portfolio</h2>
    <p>Orders use the historical 5 bp cost assumption. Coverage counts buys and sells separately
    across portfolios. Half spread is weighted by matched gross dollars. A dash means unknown.</p>{summary}
    <h2>Which dates need quotes?</h2>
    <p>Use the latest valid bid and ask within 60 seconds before the scheduled close.
    Exclude the close itself. A quote cannot establish auction fills, market impact or commissions.
    Portfolio returns remain unchanged.</p>{details}
    <p>P44 <code>{escape(p["liquidity_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
