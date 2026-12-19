"""P39 offline comparison of pooled portfolios."""
from html import escape
from pathlib import Path

from quantlab import explore_mix, explore_matched as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require


LABELS = dict(mix="Four-way mix", equal="20% BIL", fixed="30% BIL",
              bills="Same BIL target", risk="Risk target")
TITLES = dict(original="Countries and real assets", bonds="Bonds", styles="Equity styles")


def render(packet):
    body = packet["result"]
    policy, groups = body["policy"], body["groups"]
    screens = policy["screens"]
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["retrospective"] is True and screens.keys() == study.GROUPS.keys()
            and groups.keys() == {"original", *(k for k,v in screens.items() if v["state"] == "READY")},
            "Changed P39 scope")
    panels = []
    for key, title in TITLES.items():
        panels.append(f"<h2>{title}</h2>")
        if key in screens:
            screen = screens[key]
            require(screen["state"] in ("READY","BLOCKED") and bool(screen["blockers"]) == (key not in groups), "Inconsistent screen")
            panels.append(f'<p>{escape(screen["state"])} · {study.GROUPS[key]} + BIL</p>')
            for field in ("blockers", "warnings"):
                for symbol, notes in sorted(screen[field].items()):
                    panels.append(f"<p>{escape(symbol)} {field} · {escape(' / '.join(notes))}</p>")
        if key not in groups:
            continue
        result = groups[key]
        accounts, stats = result["accounts"], result["risk"]
        require(all(type(stats[k]) is int and 0 <= stats[k] <= 216 for k in ("fills","flat","capped"))
                and stats["fills"] == 216, "Invalid risk counts")
        require(accounts.keys() == LABELS.keys() == result["orders_sha256"].keys()
                and all(set(c)==set(explore_mix.CASES) for c in accounts.values())
                and result["gaps"] == explore_mix.gaps(accounts), "Changed matched comparison")
        panels.append(f'<p>Risk target capped on {stats["capped"]} of {stats["fills"]} resets since 2008. '
                      f'Zero basket volatility on {stats["flat"]} resets.</p>')
        for case, label in (("monthly","Monthly · 5 bp"),("cost15","Monthly · 15 bp"),("delay","Delayed · 5 bp")):
            rows, gaps = [], []
            for name, portfolio in LABELS.items():
                a = accounts[name][case]
                r = a["periods"]["2011–2025"]
                rows.append((portfolio, _pct(r["cagr"]), _pct(r["max_drawdown"]), _pct(a["mean_bil"]),
                             _pct(r["turnover"]), _money(a["cost_usd"])))
                if name != "mix":
                    g = result["gaps"][case][name]
                    gaps.append((portfolio, _pp(g["growth"],True), _pp(g["relief"],True),
                                 g["growth_wins"], g["loss_wins"]))
            tag = key + " " + case
            metrics = _table(tag, ["Portfolio","CAGR","Max loss","Avg BIL","Turnover","Costs"],rows)
            diff = _table(tag+" gaps",["Comparator","Growth gap","Loss relief","Growth wins","Loss wins"],gaps)
            panels.append(f"<section><h3>{label}</h3>{metrics}<details><summary>Mix versus controls</summary>"
                          f"{diff}</details></section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Matched benchmarks · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Matched benchmarks</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Monthly · 5 bp</span></div>
    <h1>Does the mix help at comparable risk?</h1>
    <p>All controls divide the balance equally among the other ETFs. Two fix the BIL allocation.
    One copies the mix’s monthly BIL target. The last uses the previous 63 daily returns above BIL
    to match estimated volatility, with at least 20% in bills. Realized risk can differ.</p>
    <p>Average BIL measures closing holdings after drift. Costs and turnover accumulate from 2011
    on accounts opened with $10,000 in 2008. Delayed orders trade one close later.
    Positive gaps favor the mix. Wins count strict improvements in five three-year windows.</p>
    {"".join(panels)}
    <p>Retrospective only. Surviving funds and previously examined periods limit interpretation.
    Each universe is scored separately.</p>
    <p>P38 <code>{escape(policy["mix_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
