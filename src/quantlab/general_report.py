"""P36 cross-universe results and screen exclusions."""
from html import escape
from pathlib import Path

from quantlab import general_gaps
from quantlab.chrono_report import LABELS
from quantlab.codec import digest, json_bytes
from quantlab.explore_general import GROUPS
from quantlab.forecast_report import _table, _pct, _pp
from quantlab.historian import require


def render(packet):
    result = packet["result"]
    policy, groups = result["policy"], result["groups"]
    screens = policy["screens"]
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["fee_bp"] == 5 and policy["bill_weight"] == "0.2" and policy["top"] == 4
            and policy["training_years"] == 3 and policy["horizons"] == [105,126,147]
            and policy["retrospective"] is True and policy["groups"] == GROUPS and screens.keys() == GROUPS.keys()
            and groups.keys() == {k for k,v in screens.items() if v["state"] == "READY"}, "Invalid P36 scope")
    panels = []
    for name, tickers in GROUPS.items():
        screen = screens[name]
        require(screen["state"] == ("BLOCKED" if screen["blockers"] else "READY"), "Invalid screen")
        panels.append(f'<h2>{name.replace("_"," ").title()} · {screen["state"]}</h2><p>{tickers} + BIL</p>')
        for field in ("blockers","warnings"):
            items = [f"<li>{escape(k)} · {escape(note)}</li>" for k,notes in sorted(screen[field].items()) for note in notes]
            if items:
                panels.append(f'<details><summary>{len(items)} {field}</summary><ul>{"".join(items)}</ul></details>')
        if name not in groups:
            continue
        case = groups[name]
        require(case["gaps"] == general_gaps.evaluate(case["accounts"]), "Changed P36 comparison")
        rows, periods = [], []
        for k,label in LABELS.items():
            values = case["accounts"][k]["periods"]
            full = values[general_gaps.FULL]
            gap = case["gaps"].get(k)
            changes = (_pp(gap["growth_gap"],True),_pp(gap["loss_relief"],True),
                       gap["growth_wins"],gap["loss_wins"]) if gap else ("—",)*4
            rows.append((label,_pct(full["cagr"]),_pct(full["max_drawdown"]),*changes))
            periods.append((label,*(_pct(values[w]["cagr"])+" / "+_pct(values[w]["max_drawdown"])
                                    for w in general_gaps.WINDOWS)))
        panels.append(_table(name,["Rule","CAGR","Max loss","Growth gap","Loss relief","Growth wins","Loss wins"],rows))
        table = _table(name+" windows",["Rule",*general_gaps.WINDOWS],periods)
        panels.append(f"<details><summary>Three-year growth / maximum loss</summary>{table}</details>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Momentum across markets · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Momentum across markets</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Monthly · 5 bp</span></div>
    <h1>Does momentum transfer across markets?</h1>
    <p>Each group compares its own nine-fund diversified control with rules holding four funds per signal.
    All reserve 20% for BIL. The annual switch uses the prior three years of net returns.
    The fixed blend averages all three signals before trading.</p>
    <p>Positive gaps indicate faster growth or smaller losses than the control in percentage points.
    Wins count strict improvements across five separate three-year windows.
    These surviving funds and previously inspected dates limit conclusions. Blocked groups receive no score.</p>
    {"".join(panels)}<p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
