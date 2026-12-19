"""P41 offline comparison of pooled portfolios."""
from html import escape
from decimal import Decimal as D
from pathlib import Path

from quantlab import history_accounts, explore_bands as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table, _pp, _pct, _money
from quantlab.historian import require


TITLES = dict(original="Countries and real assets", bonds="Bonds", styles="Equity styles")


def render(packet):
    body = packet["result"]
    policy, groups = body["policy"], body["groups"]
    screens = policy["screens"]
    require(policy["bands"] == list(study.BANDS) and policy["fees"] == list(study.FEES)
            and policy["trigger"] == "prior_close_half_l1_gte_percent" and policy["strategy"] == "mix" and (policy["start"],policy["end"]) == (2011,2025),
            "Changed P41 assumptions")
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["retrospective"] is True and screens.keys() == {"bonds","styles"} and sorted(groups) == policy["groups"]
            and groups.keys() == {"original", *(k for k,v in screens.items() if v["state"] == "READY")},
            "Changed P41 scope")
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
        days = history_accounts.sessions()
        months = [d for i,d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
        for fee in map(str, study.FEES):
            rows, gaps = [], []
            controls = result["controls"]
            base = controls["mix"]["monthly"+fee]
            def row(label, account, count):
                weight = D(account["mean_bil"])
                require(weight.is_finite() and 0 <= weight <= 1, "Invalid BIL exposure")
                period = account["periods"]["2011–2025"]
                rows.append((label, count, _pct(period["cagr"]), _pct(period["max_drawdown"]),
                             _pct(period["turnover"]), _money(account["cost_usd"]), _pct(account["mean_bil"])))
            for band in study.BANDS:
                case = result["cases"][str(band)]
                fills = case["fills"]
                account = case["accounts"][fee]
                require(fills and fills[0] == months[0] and fills == sorted(set(fills) & set(months))
                        and (band or (fills == months and account == base)), "Changed band resets")
                label = f"{band}% threshold" if band else "Monthly mix"
                row(label, account, sum(d >= "2011" for d in fills))
                if band:
                    from quantlab.friction_gaps import _compare
                    diff = _compare(base, account)
                    gaps.append((label, _pp(diff["growth"],True), _pp(diff["relief"],True),
                                 _money(diff["cost_saved"]), diff["growth_wins"], diff["loss_wins"]))
            row("Quarterly mix", controls["mix"]["quarterly"+fee], 60)
            row("30% BIL monthly", controls["fixed"]["monthly"+fee], 180)
            row("30% BIL quarterly", controls["fixed"]["quarterly"+fee], 60)
            tag = key+" "+fee
            metrics = _table(tag, ["Portfolio","Resets","CAGR","Max loss","Turnover","Costs","Avg BIL"], rows)
            changes = _table(tag+" gaps", ["Threshold","Growth gap","Loss relief","Costs saved",
                                           "Growth wins","Loss wins"], gaps)
            a = result["attribution"][fee]
            require(abs(sum(D(a[k]) for k in ("first","second","third"))-D(a["total"])) < D("1e-20"),
                    "Changed quarterly attribution")
            timing = [(k.title(), f"{100*D(a[k]):+.2f}") for k in ("first","second","third","total")]
            timing.extend((k.title()+" · "+a[k]["month"], f'{100*D(a[k]["gap"]):+.2f}') for k in ("best","worst"))
            timing_table = _table(tag+" timing", ["Month in quarter","Log points"], timing)
            panels.append(f"<section><h3>{fee} bp per dollar traded</h3>{metrics}"
                          f"<details><summary>Thresholds versus monthly mix</summary>{changes}</details>"
                          f"<details><summary>When did quarterly and monthly returns diverge?</summary>"
                          f"<p>Quarterly minus monthly, in cumulative log points. Best and worst are single months. "
                          f"Each month includes the first close’s return and any reset cost. Timing alone cannot "
                          f"identify the effect of a particular skipped trade.</p>{timing_table}</details></section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Selective rebalancing · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Selective rebalancing</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>5 · 15 · 30 bp</span></div>
    <h1>Can we skip small trades?</h1>
    <p>At each monthly signal, compare target weights with holdings at the previous close.
    Reset the whole mix if the share that would move reaches the threshold. Otherwise keep the existing holdings.
    The fixed 30% BIL controls divide the remaining balance equally.</p>
    <p>Accounts started with $10,000 in 2008. Counts, turnover and costs cover 2011–2025.
    Positive gaps favor the threshold rule. Wins count strict improvements in five three-year windows.</p>
    {"".join(panels)}
    <p>Retrospective only. The same funds and history were examined in earlier studies.</p>
    <p>P40 <code>{escape(policy["friction_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
