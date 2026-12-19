"""P37 momentum overlays."""
from html import escape
from pathlib import Path

from quantlab import chrono_audit

from quantlab.codec import digest, json_bytes
from quantlab.explore_general import GROUPS
from quantlab.forecast_report import _table, _pct, _pp
from quantlab.historian import require


LABELS = dict(equal="Diversified",relative_126="126 only",adaptive="Annual switch",
              absolute="BIL filter",volatility="Risk cap",combined="Filter + cap")


def render(packet):
    body = packet["result"]
    policy, groups = body["policy"], body["groups"]
    screens = policy["screens"]
    require(packet["research_authorized"] is policy["prospective_approved"] is policy["research_authorized"] is False
            and policy["retrospective"] is True and screens.keys() == GROUPS.keys()
            and groups.keys() == {k for k,v in screens.items() if v["state"] == "READY"}, "Invalid P37 groups")
    panels = []
    for name,tickers in GROUPS.items():
        screen = screens[name]
        require(screen["state"] == ("BLOCKED" if screen["blockers"] else "READY"),"Inconsistent group status")
        panels.append(f'<h2>{name.replace("_"," ").title()} · {screen["state"]}</h2><p>{tickers} + BIL</p>')
        notes = [f"<li>{escape(k)} · {escape(msg)}</li>" for field in ("blockers","warnings")
                 for k,items in sorted(screen[field].items()) for msg in items]
        if notes:
            panels.append(f'<details><summary>Data quality</summary><ul>{"".join(notes)}</ul></details>')
        if name not in groups:
            continue
        require(groups[name].keys() == LABELS.keys(), "Incomplete overlay comparison")
        symbols = sorted(tickers.split()+["BIL"])
        summary, details, regimes = [], [], []
        for key,label in LABELS.items():
            a = groups[name][key]
            full = a["periods"]["2011–2025"]
            part = a["attribution"]
            chrono_audit.check(part["total"],full["total_return"])
            chrono_audit.check(part["total"],sum(map(float,part["assets"].values()))+float(part["costs"]))
            chrono_audit.check(part["total"],float(part["hold"])+float(part["reset"]))
            require(float(part["costs"]) <= 0 and set(part["assets"]) == set(symbols), "Bad contributions")
            summary.append((label,*(_pct(full[k]) for k in ("cagr","max_drawdown","turnover","total_return"))))
            details.append((label,*(_pp(part["assets"][k],True) for k in symbols),
                            *(_pp(part[k],True) for k in ("costs","total","reset","hold"))))
            row = [label]
            for tag in ("up","down"):
                r = a["regimes"][tag]
                row.extend([r["sessions"],_pp(r["growth_gap"],True) if r["sessions"] else "—"])
            regimes.append(row)
        panels.append(_table(name,["Portfolio","CAGR","Max loss","Turnover","Total return"],summary))
        gap = _table(name+" regimes",["Portfolio","Up days","Up gap","Down days","Down gap"],regimes)
        assets = _table(name+" attribution",["Portfolio",*symbols,"Costs","Total","Reset","Hold"],details)
        panels.append(f"<details><summary>Market regimes and contributions</summary>{gap}{assets}</details>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Momentum risk controls · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Momentum risk controls</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Monthly · 5 bp</span></div>
    <h1>Did the risk controls help?</h1>
    <p>Compare each overlay with 126-session momentum. The filter moves losing selections versus BIL
    into bills. The cap scales down risky weights when 63-session annualized volatility relative to BIL
    exceeds 10%. All signals use prior closes. Turnover is cumulative.</p>
    <p>Up means the diversified control had a nonnegative trailing 126-session return before the day.
    Gaps show annualized log growth relative to that control within each regime.</p>
    <p>Fund contributions plus costs sum to cumulative return in percentage points. Reset and hold days
    split that same return by trading activity. This breakdown does not isolate the causal effect of trading.</p>
    <p>Exploratory results reuse historical data and surviving funds. No prospective approval.</p>
    {"".join(panels)}<p>P36 <code>{escape(policy["general_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
