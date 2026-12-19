"""P38 offline comparison of pooled portfolios."""
from html import escape
from pathlib import Path

from quantlab import explore_mix as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require

LABELS = dict(equal="Diversified", relative_126="Momentum", absolute="BIL filter", volatility="Risk cap")
NAMES = {"mix":"Four-way mix",**LABELS,**{"omit_"+k:"Without "+v for k,v in LABELS.items()}}


def render(packet):
    body = packet["result"]
    accounts,policy = body["accounts"],body["policy"]
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["retrospective"] is True and policy["components"] == list(LABELS)
            and accounts.keys() == NAMES.keys() == body["orders_sha256"].keys()
            and study.sensitivity(accounts) == body["sensitivity"],"Changed P38 comparison")
    panels = []
    for case,title in (("monthly","Monthly · 5 bp"),("cost15","Monthly · 15 bp"),("delay","Delayed · 5 bp")):
        rows,gaps = [],[]
        for name,label in NAMES.items():
            a = accounts[name][case]
            r = a["periods"]["2011–2025"]
            rows.append((label,_pct(r["cagr"]),_pct(r["max_drawdown"]),_pct(a["mean_bil"]),
                         _pct(r["turnover"]),_money(a["cost_usd"])))
            if name != "mix":
                g = body["sensitivity"][case][name]
                gaps.append((label,_pp(g["growth"],True),_pp(g["relief"],True),
                             g["growth_wins"],g["loss_wins"]))
        metrics = _table(case,["Portfolio","CAGR","Max loss","Avg BIL","Turnover","Costs"],rows)
        diff = _table(case+" gaps",["Comparator","Growth gap","Loss relief","Growth wins","Loss wins"],gaps)
        panels.append(f"<section><h2>{title}</h2>{metrics}<details><summary>Mix versus alternatives</summary>"
                      f"{diff}</details></section>")
    data = body["diversification"]
    from decimal import Decimal as D
    shares = data["risk_shares"]
    require(set(shares)==set(LABELS) and (all(v is None for v in shares.values()) or
            (all(v is not None for v in shares.values()) and abs(sum(map(D,shares.values()))-1)<D("1e-12"))),
            "Invalid risk shares")
    for k in LABELS:
        for j in LABELS:
            v = data["correlation"][k][j]
            require(v == data["correlation"][j][k] and (v is None or abs(D(v)) <= 1),
                    "Invalid correlation")
    def number(x):
        return "—" if x is None else f"{float(x):.3f}"
    matrix = []
    for name,label in LABELS.items():
        share = data["risk_shares"][name]
        matrix.append((label,*(number(data["correlation"][name][k]) for k in LABELS),
                       _pct(data["volatility"][name]), "—" if share is None else _pct(share)))
    table = _table("Dependence",["Component",*LABELS.values(),"Volatility","Risk share"],matrix)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Multi-strategy portfolios · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Multi-strategy portfolios</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Monthly · 5 bp</span></div>
    <h1>Did combining strategies help?</h1>
    <p>Each portfolio splits its monthly target evenly between countries and real assets.
    The mix gives four strategies equal weight. Removing one divides its weight across the other three.
    Only the net ETF trades incur costs.</p>
    <p>Average BIL is the mean closing weight. Turnover and costs accumulate from 2011 on accounts
    started with $10,000 in 2008. Delayed resets trade one session later.</p>
    <p>Positive gaps favor the mix. Wins count strict improvements across five three-year windows.</p>
    {"".join(panels)}
    <h2>How much risk did the components share?</h2>
    <p>Monthly 5 bp case. Annualized mix volatility was {_pct(data["volatility"]["mix"])}.
    Mean component volatility divided by mix volatility was {number(data["ratio"])}.</p>
    {table}<p>Correlations use daily net returns. Risk shares describe a hypothetical daily equal-weight
    combination. Actual monthly holdings drift. Surviving funds, shared positions and previously seen history
    limit these exploratory comparisons. US sectors remain excluded.</p>
    <p>P37 <code>{escape(policy["overlays_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
