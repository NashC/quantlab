"""Matched comparisons of independently checked rotation ledgers."""
from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab import momentum_report, momentum_verify
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require


LABELS = {"strategy": "Rotation", "monthly": "Equal reset", "benchmark": "Equal hold"}
COLORS = ("#0d9488", "#e58a30", "#8089d7")


def risk(rows):
    peak = D(10000)
    longest = current = 0
    returns = []
    for row in rows:
        value = D(row["wealth_usd"])
        peak = max(peak, value)
        current = current + 1 if value < peak else 0
        longest = max(current, longest)
        returns.append(D(row["net_return"]))
    mean = sum(returns) / len(returns)
    vol = (sum((r-mean)**2 for r in returns)*252/(len(returns)-1)).sqrt()
    return dict(longest=longest, open_sessions=current, volatility=str(vol))


def evaluate(policy, panel, warnings):
    from quantlab import rotation_account, rotation_rules, rotation_audit, rotation_dates

    spec = policy["spec"]
    fee = spec["fee_bp"]
    orders = rotation_rules.build(panel, spec)
    days = [d for d in rotation_dates.sessions(spec) if d >= policy["entry"]]
    require(orders.keys() == LABELS.keys() and days[-1] == policy["through"], "Different comparison scope")
    rotation_audit.schedules(panel, spec, orders, days[0])
    results = {}
    for name, schedule in orders.items():
        require(min(schedule) == days[0], "Different entry")
        rows = rotation_account.ledger(panel, schedule, fee, spec=spec)
        with localcontext(Context(prec=50)):
            summary = momentum_report._account("BIL", rows, days)
            momentum_verify.verify_summary("BIL", {str(fee): {name: rows}}, {str(fee): {name: summary}})
            results[name] = dict(summary=summary, risk=risk(rows),
                                 wealth=[r["wealth_usd"] for r in rows],
                                 drawdown=[r["drawdown"] for r in rows])
            rotation_audit.risk(rows, results[name]["risk"])
    return dict(policy=policy, warnings=warnings, accounts=results, days=days,
                orders={d:{k:str(v) for k,v in w.items()} for d,w in orders["strategy"].items()})


def chart(accounts, field, start, end):
    series = [[float(v) for v in accounts[k][field]] for k in LABELS]
    roof = max(max(values) for values in series) or 1
    label = f"${roof:,.0f}" if field == "wealth" else f"{roof:.1%}"
    paths = []
    for values, color in zip(series, COLORS, strict=True):
        points = " ".join(f"{800*i/(len(values)-1):.2f},{156-150*v/roof:.2f}"
                          for i,v in enumerate(values))
        paths.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.8" points="{points}"/>')
    return (f'<p>Scale from 0 to {label}</p><svg role="img" aria-label="{field} over time" '
            f'viewBox="0 0 800 162" width="100%">{"".join(paths)}</svg>'
            f'<div style="display:flex;justify-content:space-between"><span>Jan {start}</span><span>Dec {end}</span></div>')


def render(packet):
    from quantlab.rotation_rules import sizing_note
    result = packet["result"]
    s = result["policy"]["spec"]
    start, end = s.get("start_year", 2017), s.get("end_year", 2025)
    accounts = result["accounts"]
    rows = []
    for key, label in LABELS.items():
        m, r = accounts[key]["summary"], accounts[key]["risk"]
        rows.append((label, f'${D(m["ending_wealth_usd"]):,.2f}', f'{D(m["cagr"]):.2%}',
                     f'{D(m["max_drawdown"]):.2%}', f'{D(r["volatility"]):.2%}',
                     str(r["longest"]), str(r["open_sessions"]), f'{1-D(m["mean_weight"]):.2%}',
                     f'{D(m["turnover"]):.2f}', f'${D(m["cost_usd"]):,.2f}'))
    stats = _table("Performance", ["Account","Final","CAGR","Max loss","Volatility","Longest","Open",
                                   "Mean ex-BIL","Turnover ×","Costs"], rows)
    legend = " · ".join(f'<span style="border-left:5px solid {color};padding-left:5px">{label}</span>'
                         for color,label in zip(COLORS,LABELS.values()))
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Rotation comparison</title><style>{css}code{{overflow-wrap:anywhere}}</style>
    <main><p>Exploratory · {start}–{end} · $10,000 · {s['fee_bp']} bp per traded dollar</p>
    <h1>Top {s['top_n']} · {s['frequency']} rotation</h1>
    <p>{escape(', '.join(s['symbols']))} · {s['lookback']} sessions · {s['equity_cap_pct']}% equity cap
    on {escape(', '.join(s['equities']) or 'no selected ETFs')} at fills.</p>
    <p>Rank by trailing total return at period end. Buy at the next close. Ties use ticker order.{sizing_note(s)}
    All accounts send excess equity weight to BIL. Equal reset rebalances the full universe on
    the same dates. Equal hold keeps the initial positions.</p>
    {stats}<p>Longest and open count underwater sessions. Volatility uses daily net returns annualized
    over 252 sessions. Higher drawdown means a deeper loss.</p>
    <section><h2>Wealth</h2>{legend}{chart(accounts,'wealth', start, end)}</section>
    <section><h2>Drawdown</h2>{legend}{chart(accounts,'drawdown', start, end)}</section>
    <h2>Limitations</h2><p>Historical selection and user-supplied equity classifications. No prospective approval.</p>
    {''.join('<p>'+escape(w)+'</p>' for w in result['warnings'])}
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></html>"""
