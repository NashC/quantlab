"""P53 offline fixed reserve comparisons."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.general_gaps import FULL, WINDOWS
from quantlab.historian import require
from quantlab import lag_periods, feedback_report, fixed_grid


def render(packet):
    body = packet["result"]
    p, groups = body["policy"], body["groups"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"]
            is False and p["retrospective"] is True and p["annual_sessions"] == 252
            and p["benchmark"] == "BIL" and p["fixed_pct"] == [20,30,40,50,60] and p["order_cost_bp"] == 5 and p["lags"] == [0,1,5]
            and (p["start"],p["end"]) == (2011,2025)
            and groups.keys() == {"bonds","global"}, "Unexpected P53 scope")
    from quantlab.history_accounts import sessions
    from decimal import Context, localcontext
    counts = {w:sum(w[:4] <= day[:4] <= w[-4:] for day in sessions()) for w in WINDOWS}
    tables = []
    labels = {"scaled":"Scaled", "risk":"Downside", **{v:v+"%" for v in fixed_grid.RESERVES}}
    for group in ("bonds","global"):
        levels, differences = [], []
        name = group.title()
        cases = groups[group]
        require(cases.keys() == {"0","1","5"}, "Incomplete delay grid")
        for lag in ("0","1","5"):
            case = cases[lag]
            require(case.keys() == labels.keys(), "Incomplete reserve grid")
            base = case["scaled"]["account"]
            for key, label in labels.items():
                entry = case[key]
                account, realized = entry["account"], entry["realized"]
                require(realized.keys() == {FULL,*WINDOWS} and all(
                    D(x).is_finite() and D(x) >= 0 for x in realized.values()), "Invalid realized risk")
                with localcontext(Context(prec=85)):
                    pooled = sum(counts[w] * D(realized[w])**2 for w in WINDOWS)
                    require(abs((pooled / sum(counts.values())).sqrt() - D(realized[FULL])) < D("1e-60"),
                            "Inconsistent realized risk periods")
                require(entry["gap"] == lag_periods.compare(base, account), "Changed reserve comparison")
                row = account["periods"][FULL]
                levels.append((label,lag,f'{D(row["cagr"]):.3%}',f'{D(row["max_drawdown"]):.3%}',
                               f'{D(realized[FULL]):.3%}',f'{D(account["cost_usd"]):.2f}'))
                if key != "scaled":
                    differences.append((label,lag,*feedback_report.gap(entry["gap"],base,account)))
        accounts = _table(name, ["BIL rule","Lag","CAGR","Max drawdown","Downside","Cost USD"], levels)
        spread = _table(name+" gaps", ["BIL rule","Lag","Growth pp","Drawdown pp","Cost USD","Wins / ties / losses"], differences)
        tables.append(f"<h2>{name}</h2>{accounts}<h3>Differences from scaled equal weights</h3>{spread}")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Fixed bill reserves · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Fixed bill reserves</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two baskets</span></div>
    <h1>How do fixed bill allocations compare with monthly risk matching?</h1>
    <p>Percentage rows reset BIL to a fixed target and split the remainder equally.
    Scaled adjusts the BIL target to match estimated downside risk. Downside uses the P51
    fund weights with 20% in BIL. Lag counts trading sessions after each scheduled close
    except entry. All accounts pay 5 bp per dollar traded.</p>
    <p>Downside in the results column measures annualized daily shortfalls against BIL,
    including trading costs. Positive drawdown differences mean deeper losses.
    Growth and drawdown gaps use percentage points. Wins count higher growth than Scaled
    over five consecutive three-year periods.</p>
    {"".join(tables)}
    <p>The grid was chosen after examining P52. All cases share the same history and
    use 2008–2010 for warmup. Historical comparisons do not establish future performance.</p>
    <p>P52 <code>{escape(p["match_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
