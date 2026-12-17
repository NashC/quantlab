"""Private, self-contained P18 readiness and matched portfolio report."""

from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path

_STUDIES = ("gold", "nasdaq", "international")
_ARMS = ("benchmark", "portfolio")


def _allocation(arm):
    weights = " · ".join(f"{D(value).normalize():f}% {escape(code)}"
                         for code, value in sorted(arm["weights"].items()) if D(value))
    return weights + " · " + escape(arm["frequency"].replace("_", " "))


def _check(body, key):
    study = body["studies"][key]
    ready = study["state"] == "READY"
    plan = body["plans"][key]
    coverage = (f"{study['common_sessions']:,} of {study['expected_sessions']:,} common sessions"
                if study["bundle_sha256"] else "No complete pin")
    change = body["changes"].get(key)
    notes = ""
    for field in ("blockers", "warnings"):
        messages = study[field]
        if messages:
            items = "".join(f"<li>{escape(msg)}</li>" for msg in messages)
            opened = " open" if field == "blockers" else ""
            notes += (f'<details{opened}><summary>{field.title()} ({len(messages)})</summary>'
                      f'<ul>{items}</ul></details>')
    return f"""<div class="check">
    <div class="line"><b>{'2025 check' if key.endswith('-2025') else 'Full period'}</b>
    <strong class="{'ready' if ready else 'blocked'}">{escape(study['state'])}</strong></div>
    <div class="caption">{escape(plan['start'])} – {escape(plan['through'])}</div>
    <div>{coverage}</div>
    {f'<div class="change">{escape(change)}</div>' if change else ''}{notes}</div>"""


def _card(body, key):
    plan = body["plans"][key]
    result = body["results"].get(key)
    link = ""
    if result:
        metrics = result["summary"]
        gap = D(metrics["portfolio"]["ending_wealth_usd"]) - D(metrics["benchmark"]["ending_wealth_usd"])
        link = f'<a href="#{key}">{_delta(gap, True)} vs benchmark · View results ↓</a>'
    return f"""<section class="card">
    <h2>{escape(plan['name'])}</h2>
    <div class="allocations"><b><i></i>Benchmark</b><br>{_allocation(plan['benchmark'])}
    <br><b><i class="portfolio"></i>Portfolio</b><br>{_allocation(plan['portfolio'])}</div>
    {_check(body, key)}{_check(body, key + '-2025')}{link}</section>"""


def _delta(value, money=False):
    unit = "$" if money else ""
    suffix = "" if money else " pp"
    size = abs(value) if money else abs(value) * 100
    amount = f"{unit}{size:,.2f}"
    if size and size <= D(".005"):
        amount = f"&lt;{unit}0.01"
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return sign + amount + suffix


def _table(label, rows):
    return f"""<div class="metrics" role="region" aria-label="{label}" tabindex="0"><table>
    <thead><tr><th scope="col">{label}</th><th scope="col">Benchmark</th>
    <th scope="col">Portfolio</th><th scope="col">Difference</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>"""


def _metrics(summary):
    rows = []
    for field, label in (("ending_wealth_usd", "Ending wealth"), ("cagr", "CAGR"),
                         ("max_drawdown", "Max drawdown"), ("cost_usd", "Trading costs")):
        b, p = (D(summary[k][field]) for k in _ARMS)
        if field == "max_drawdown":
            b, p = -b, -p
        money = field.endswith("_usd")
        cells = "".join(f"<td>${v:,.2f}</td>" if money else f"<td>{v:z.2%}</td>" for v in (b, p))
        rows.append(f'<tr><th scope="row">{label}</th>{cells}<td>{_delta(p - b, money)}</td></tr>')
    return _table("Full period", rows)


def _episode(name, event):
    heading = f"<h3>{name.title()}’s deepest drawdown</h3>"
    if event is None:
        return heading + "<p>No drawdown during this period.</p>"
    start = "Initial cash" if event["peak"] == "initial_cash" else escape(event["peak"])
    end = event["recovery"]
    days = event["days_from_trough"]
    recovery = (f"Recovered on {escape(end)}" if end else "Still below the peak at the final close")
    timing = f"{recovery}, {days:,} {'day' if days == 1 else 'days'} after the low."
    b, p, diff = (event[k] for k in (*_ARMS, "difference"))
    rows = [f'<tr><th scope="row">Net return</th><td>{D(b["net_return"]):z.2%}</td>'
            f'<td>{D(p["net_return"]):z.2%}</td><td>{_delta(D(diff["net_return"]))}</td></tr>']
    drivers = []
    for symbol in sorted(diff["sleeves"]):
        drivers.append((escape(symbol), [D(arm["sleeves"][symbol]) for arm in (b, p, diff)]))
    drivers.append(("Trading costs", [D(arm["costs"]) for arm in (b, p, diff)]))
    for label, values in drivers:
        cells = "".join(f"<td>{_delta(v)}</td>" for v in values)
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    label, values = max(drivers, key=lambda row: abs(row[1][2]))
    note = (f"{label} accounted for the largest difference ({_delta(values[2])})."
            if values[2] else "All contributions matched.")
    return f"""{heading}<p><b>{-D(event['loss']):.2%}</b> · {start} → {escape(event['trough'])}<br>
    {timing}</p>{_table("Peak to low", rows)}<p class="caption">{note}</p>"""


def _result(body, key):
    plan, result = body["plans"][key], body["results"][key]
    episodes = "".join(f'<div>{_episode(k, result["episodes"][k])}</div>' for k in _ARMS)
    return f"""<section class="result" id="{key}">
    <div class="line"><h2>{escape(plan['name'])}</h2><a href="#overview">Overview ↑</a></div>
    <div class="caption">{escape(plan['start'])} – {escape(plan['through'])} ·
    ${D(plan['starting_cash_usd']):,.2f} each · {escape(plan['fee_bp'])} bp per dollar bought or sold,
    including entry. No final sale.</div>
    {_metrics(result['summary'])}
    <div class="pair">{episodes}</div></section>"""


def _sources(body):
    limitations = dict.fromkeys(note for row in body["studies"].values() for note in row.get("limitations", []))
    notes = "".join(f"<li>{escape(note)}</li>" for note in limitations)
    rows = []
    for key in sorted(body["studies"]):
        pin = body["studies"][key]["bundle_sha256"] or "No complete pin"
        rows.append(f'<dt>{escape(key)} · bundle</dt><dd>{escape(pin)}</dd>')
        if key in body["results"]:
            rows.append(f'<dt>{escape(key)} · run</dt><dd>{escape(body["results"][key]["id"])}</dd>')
    return (f'<details><summary>Assumptions, bundles and run identifiers</summary>'
            f'<ul>{notes}</ul><dl>{"".join(rows)}</dl></details>')


def render(body: dict) -> str:
    """Render verified local data only. 2025 checks and blocked studies must never show scores."""
    studies, results = body["studies"], body["results"]
    allowed = {k for k in _STUDIES if studies[k]["state"] == "READY" and not studies[k]["blockers"]}
    if body["research_authorized"] is not False or not results.keys() <= allowed:
        raise ValueError("Expected exploratory results for ready full-period studies only")
    with localcontext(Context(prec=60)):
        cards = "".join(_card(body, k) for k in _STUDIES)
        scores = "".join(_result(body, k) for k in _STUDIES if k in results)
    title = "Matched portfolio comparisons" if results else "Dataset readiness"
    mode = "Readiness only. No portfolio scores were produced."
    if results:
        mode = ("Differences are portfolio minus benchmark. A positive drawdown difference means a smaller maximum loss. "
                "CAGR is compound annual growth. Each drawdown compares both accounts over the same dates. "
                "Fund contributions and trading costs add to net return before rounding. "
                "The tables use pp for percentage points.")
    checkpoint = body["checkpoint"]
    css = "".join(Path(__file__).with_name(f"explore_{name}.css").read_text(encoding="utf-8")
                  for name in ("workspace", "report"))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{title} · QuantLab</title><style>{css}</style></head><body>
    <header><div><strong>QuantLab</strong><span>Portfolio research</span><small>Exploratory only</small></div></header>
    <main id="overview"><div class="period">P18 · Private offline report
    <span>Checked {escape(body['checked_utc'])}</span></div>
    <h1>{title}</h1>
    <p class="intro">These histories come from one provider (EODHD). A fixed set of surviving ETFs can bias results.
    Ready means the data passed local checks. No formal approval or automatic trading.
    The 2025 checks are for readiness only. That year overlaps the full comparison.</p>
    <div class="source"><b>{len(allowed)} of {len(_STUDIES)} full periods ready</b>
    <span>Checkpoint {escape(checkpoint['vintage'])} · {checkpoint['responses']:,} responses</span>
    <span>Database {escape(body['database_state'])} · Projection lag {body['projection_lag_receipts']:,} receipts</span></div>
    <div class="cards">{cards}</div><p class="takeaway">{mode}</p>{scores}
    <footer>{_sources(body)}</footer></main></body></html>"""
