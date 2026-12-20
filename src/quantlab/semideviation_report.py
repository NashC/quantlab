"""P51 offline downside weighting and missed reset comparisons."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.general_gaps import FULL
from quantlab.historian import require
from quantlab import lag_periods, feedback_report


def render(packet):
    body = packet["result"]
    p, groups = body["policy"], body["groups"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"]
            is False and p["retrospective"] is True and p["lookback"] == 126
            and p["bil_pct"] == 20 and p["order_cost_bp"] == 5 and p["lags"] == [0,1,5]
            and (p["start"],p["end"]) == (2011,2025)
            and groups.keys() == {"bonds","global"}, "Unexpected P51 scope")
    impact, levels, differences = [], [], []
    for group in ("bonds","global"):
        require(groups[group].keys() == {"0","1","5"}, "Incomplete delay grid")
        for lag in ("0","1","5"):
            c = groups[group][lag]
            name = group.title()
            loss = c["losses"]
            details = loss["details"]
            require(0 < len(details) == loss["total"] and all(
                loss["worst_"+key] == details[loss["worst_"+kind+"_date"]][key]
                and loss["worst_"+kind+"_date"] == max(sorted(details), key=lambda d: D(details[d][key]))
                and loss[count] == sum(D(row[key]) > D("1e-8") for row in details.values())
                for key,kind,count in (("wealth_pct","wealth","behind"),("drawdown_pp","drawdown","deeper"))
            ), "Changed omission summary")
            impact.append((name,lag,loss["total"],loss["behind"],loss["deeper"],
                           f'{D(loss["worst_wealth_pct"]):+.3f}',loss["worst_wealth_date"],
                           f'{D(loss["worst_drawdown_pp"]):+.3f}',loss["worst_drawdown_date"]))
            equal, risk = c["equal"], c["risk"]
            require(c["gap"] == lag_periods.compare(equal, risk), "Changed weight comparison")
            differences.append((name,lag,*feedback_report.gap(c["gap"],equal,risk)))
            for label, account in (("Equal",equal),("Downside",risk)):
                row = account["periods"][FULL]
                levels.append((name,lag,label,f'{D(row["cagr"]):.3%}',f'{D(row["max_drawdown"]):.3%}',
                               f'{D(account["cost_usd"]):.2f}'))
    counts = _table("Misses", ["Basket","Lag","Tests","Behind","Deeper","Worst shortfall %","Missed date",
                               "Worst extra drawdown pp","Missed date"], impact)
    spread = _table("Differences", ["Basket","Lag","Growth pp","Drawdown pp","Cost USD","Wins / ties / losses"], differences)
    accounts = _table("Accounts", ["Basket","Lag","Weights","CAGR","Max drawdown","Cost USD"], levels)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Downside weights · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Downside weights</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two baskets</span></div>
    <h1>Did weighting by downside risk reduce drawdowns?</h1>
    <p>Both portfolios target 20% in BIL monthly. The remainder goes equally to each fund
    or in inverse proportion to its downside deviation over the previous 126 sessions.
    The bond basket has nine other funds. The global basket has eighteen.</p>
    <h2>Downside minus equal weights</h2>
    <p>Positive growth means higher annualized return. Positive drawdown means a deeper loss.
    Differences are in percentage points (pp). Wins compare growth over five consecutive three-year
    windows. Lag counts trading sessions after the scheduled close, with entry unchanged.</p>{spread}
    <h2>Portfolio results</h2>
    <p>Targets use information through the prior close. Both accounts pay 5 bp per dollar traded
    and use 2008–2010 for warmup. Results share the same history and are exploratory.</p>{accounts}
    <h2>Separate test · What did missing one reset cost?</h2>
    <p>Each P50 test skips one trade under the 20% threshold rule and revisits later decisions.
    Behind counts lower ending wealth and Deeper counts larger drawdowns versus uninterrupted
    threshold trading at the same lag. Positive shortfalls indicate harm. Dates identify the skipped trade.</p>{counts}
    <p>P50 <code>{escape(p["missed_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
