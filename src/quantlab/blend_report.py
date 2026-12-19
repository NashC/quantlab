"""Private P34 momentum comparison."""

from html import escape
from pathlib import Path

from quantlab import blend_sensitivity
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _money, _pct, _pp, _table
from quantlab.historian import require

LABELS = {"blend":"All three", "equal":"Diversified", "relative_105":"105 only",
          "relative_126":"126 only", "relative_147":"147 only", "omit_105":"126 + 147",
          "omit_126":"105 + 147", "omit_147":"105 + 126"}


def render(packet):
    body = packet["result"]
    policy, accounts = body["policy"], body["accounts"]
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["retrospective"] is True and policy["horizons"] == [105,126,147]
            and policy["execution"] == {"monthly":[5,0],"cost15":[15,0],"delay":[5,1]}
            and accounts.keys() == LABELS.keys() == body["orders_sha256"].keys()
            and body["sensitivity"] == blend_sensitivity.evaluate(accounts), "Changed blend comparison")
    panels = []
    for case, title in (("monthly","Monthly · 5 bp"),("cost15","Monthly · 15 bp"),("delay","Delayed · 5 bp")):
        rows = []
        for name, label in LABELS.items():
            a = accounts[name][case]
            rows.append((label,_pct(a["cagr"]),_pct(a["max_drawdown"]),_money(a["ending_wealth_usd"]),
                         _pct(a["turnover"]),_money(a["cost_usd"])))
        table = _table(case, ["Lookbacks","CAGR","Max loss","Ending wealth","Turnover","Fees"], rows)
        changes = []
        for k, label in (("cagr","CAGR"),("max_drawdown","Max loss"),("turnover","Turnover"),("cost_usd","Fees")):
            s = body["sensitivity"][case][k]
            fmt = _money if k == "cost_usd" else _pp
            changes.append((label, *(fmt(s[j]) for j in ("single_range","omission_range","max_shift","vs_equal"))))
        delta = _table(case+" sensitivity", ["Measure","Single range","Pair range","Largest shift","Vs diversified"], changes)
        panels.append(f"<section><h2>{title}</h2>{table}{delta}</section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Momentum blends · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Momentum blends</span><small>Exploratory</small></header>
    <main><div class="period">2008–2025<span>$10,000 initial cash</span></div>
    <h1>Does blending reduce sensitivity?</h1>
    <p>Each signal selects four funds and holds 20% in BIL. Blends average target weights before trading.
    The diversified control spreads 80% across eleven funds and keeps 20% in BIL.</p>
    <p>Ranges measure the spread across single lookbacks and two-lookback pairs. Largest shift measures the
    biggest absolute change from dropping one signal. The final column subtracts the diversified control from
    the full blend. Negative loss gaps mean smaller drawdowns.</p>
    <p>Turnover and fees are cumulative. Delayed execution moves each reset after entry one close later.
    Prior results informed this comparison. Averaging can mechanically narrow ranges. Surviving funds and
    reused history limit conclusions.</p>{"".join(panels)}
    <p>P32 <code>{escape(policy["downside_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
