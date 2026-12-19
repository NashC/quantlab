"""P40 offline comparison of pooled portfolios."""
from html import escape
from pathlib import Path

from quantlab import friction_gaps, explore_friction as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require


LABELS = dict(mix="Four-way mix", bills="Same BIL target", fixed="30% BIL")
TITLES = dict(original="Countries and real assets", bonds="Bonds", styles="Equity styles")


def render(packet):
    body = packet["result"]
    policy, groups = body["policy"], body["groups"]
    screens = policy["screens"]
    require(policy["names"] == list(study.NAMES) and policy["fees"] == list(study.FEES)
            and policy["modes"] == list(study.MODES) and (policy["start"],policy["end"]) == (2011,2025),
            "Changed P40 assumptions")
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["retrospective"] is True and screens.keys() == {"bonds","styles"} and sorted(groups) == policy["groups"]
            and groups.keys() == {"original", *(k for k,v in screens.items() if v["state"] == "READY")},
            "Changed P40 scope")
    panels = []
    for key, title in TITLES.items():
        panels.append(f"<h2>{title}</h2>")
        if key in screens:
            screen = screens[key]
            require(screen["state"] in ("READY","BLOCKED") and bool(screen["blockers"]) == (key not in groups), "Inconsistent screen")
            panels.append(f'<p>{escape(screen["state"])}</p>')
            for field in ("blockers", "warnings"):
                for symbol, notes in sorted(screen[field].items()):
                    panels.append(f"<p>{escape(symbol)} {field} · {escape(' / '.join(notes))}</p>")
        if key not in groups:
            continue
        result = groups[key]
        accounts = result["accounts"]
        require(result["gaps"] == friction_gaps.evaluate(accounts)
                and result["advantages"] == study.advantages(accounts), "Changed P40 comparison")
        for fee in study.FEES:
            rows, gaps, leads = [], [], []
            for name, label in LABELS.items():
                for mode in study.MODES:
                    case = mode + str(fee)
                    a = accounts[name][case]
                    from decimal import Decimal
                    weight = Decimal(a["mean_bil"])
                    require(weight.is_finite() and 0 <= weight <= 1, "Invalid BIL exposure")
                    period = a["periods"]["2011–2025"]
                    rows.append((label, mode.title(), _pct(period["cagr"]), _pct(period["max_drawdown"]),
                                 _pct(period["turnover"]), _money(a["cost_usd"]), _pct(a["mean_bil"])))
                    if name != "mix":
                        lead = result["advantages"][case][name]
                        leads.append((label, mode.title(), _pp(lead["growth"],True), _pp(lead["relief"],True)))
                g = result["gaps"][name][str(fee)]
                gaps.append((label, _pp(g["growth"],True), _pp(g["relief"],True),
                             _pct(g["turnover_saved"]), _money(g["cost_saved"]), g["growth_wins"], g["loss_wins"]))
            tag = f"{key} {fee}"
            metrics = _table(tag, ["Portfolio","Reset","CAGR","Max loss","Turnover","Costs","Avg BIL"], rows)
            change = _table(tag+" gaps", ["Portfolio","Growth gap","Loss relief","Turnover saved",
                                            "Costs saved","Growth wins","Loss wins"], gaps)
            controls = _table(tag+" leads", ["Control","Reset","Growth gap","Loss relief"], leads)
            panels.append(f"<section><h3>{fee} bp per dollar traded</h3>{metrics}"
                          f"<details><summary>Quarterly versus monthly</summary>{change}</details>"
                          f"<details><summary>Mix versus controls</summary>{controls}</details></section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Trading costs · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Trading costs</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>5 · 15 · 30 bp</span></div>
    <h1>Does trading less often help?</h1>
    <p>Quarterly accounts trade at the first close in January, April, July and October.
    They skip intervening signals. This changes holdings as well as costs. The controls divide
    the balance equally after copying the mix’s BIL target or reserving 30% for BIL.</p>
    <p>Costs and turnover accumulate from 2011 on accounts opened with $10,000 in 2008.
    Average BIL measures closing weights. Positive gaps favor the first option in each comparison.
    Wins count strict improvements across five three-year windows.</p>
    {"".join(panels)}
    <p>These retrospective results depend on surviving funds and assumed trading costs.
    A reversal between tested costs does not identify an exact break-even price.</p>
    <p>P39 <code>{escape(policy["matched_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
