"""P52 offline downside risk matching comparisons."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.general_gaps import FULL
from quantlab.historian import require
from quantlab import lag_periods, feedback_report, downmatch_metrics


def render(packet):
    body = packet["result"]
    p, groups = body["policy"], body["groups"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"]
            is False and p["retrospective"] is True and p["lookback"] == 126
            and p["benchmark"] == "BIL" and p["minimum_bil_pct"] == 20 and p["order_cost_bp"] == 5 and p["lags"] == [0,1,5]
            and (p["start"],p["end"]) == (2011,2025)
            and groups.keys() == {"bonds","global"}, "Unexpected P52 scope")
    fits, levels, differences = [], [], []
    for group in ("bonds","global"):
        name = group.title()
        data = groups[group]
        cases = data["cases"]
        require(cases.keys() == {"0","1","5"}, "Incomplete delay grid")
        targets = {day:{"BIL":D(reserve)} for day,reserve in data["reserves"].items()}
        fit = downmatch_metrics.summarize(targets, data["stats"])
        require(fit == data["summary"], "Changed match summary")
        fits.append((name,fit["total"],fit["capped"],f'{D(fit["mean_bil"]):.2%}',
                     f'{D(fit["mean_gap_bp"]):.4f}', f'{D(fit["worst_gap_bp"]):.4f}'))
        for lag in ("0","1","5"):
            c = cases[lag]
            equal, risk = c["scaled"], c["risk"]
            require(c["gap"] == lag_periods.compare(equal, risk), "Changed weight comparison")
            differences.append((name,lag,*feedback_report.gap(c["gap"],equal,risk)))
            for label, account in (("Scaled equal",equal),("Downside",risk)):
                row = account["periods"][FULL]
                levels.append((name,lag,label,f'{D(row["cagr"]):.3%}',f'{D(row["max_drawdown"]):.3%}',
                               f'{D(account["cost_usd"]):.2f}'))
    match = _table("Matching", ["Basket","Months","Capped","Mean BIL","Mean gap bp","Worst gap bp"], fits)
    spread = _table("Differences", ["Basket","Lag","Growth pp","Drawdown pp","Cost USD","Wins / ties / losses"], differences)
    accounts = _table("Accounts", ["Basket","Lag","Weights","CAGR","Max drawdown","Cost USD"], levels)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Matching downside risk · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Matching downside risk</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two baskets</span></div>
    <h1>Could equal weights with more bills match the downside portfolio?</h1>
    <p>The downside portfolio uses P51 targets. The comparator splits its risky allocation
    equally, adjusting BIL monthly to match estimated downside risk. Both keep at least 20% in
    bills at each reset and pay 5 bp per dollar traded.</p>
    <h2>How close was the match?</h2>
    <p>We measure daily shortfalls relative to BIL over 126 sessions through the prior close.
    Capped months would need more than 80% in risky funds. Gaps are absolute differences in
    estimated daily downside deviation in basis points. Mean BIL uses scheduled targets.
    Realized risks can differ even when estimates match.</p>{match}
    <h2>Downside minus scaled equal weights</h2>
    <p>Positive growth means higher annualized return. Positive drawdown means a deeper loss.
    Differences are in percentage points. Wins compare growth across five consecutive three-year
    windows. Lag counts trading sessions after the scheduled close with entry unchanged.</p>{spread}
    <h2>Portfolio results</h2>
    <p>Both accounts use 2008–2010 for warmup. The baskets contain nine bond funds or eighteen
    country and real asset funds alongside BIL. These comparisons reuse historical data.</p>{accounts}
    <p>P51 <code>{escape(p["weights_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
