"""Historical drawdowns and transparent single-step shocks for audited Studio accounts."""
from decimal import Context, Decimal as D, localcontext
from html import escape

from quantlab import rotation_account, rotation_report, rotation_rules
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


WINDOWS = (
    ("2011 selloff", "2011-07-22", "2011-10-03"),
    ("Late 2018", "2018-09-20", "2018-12-24"),
    ("Pandemic selloff", "2020-02-19", "2020-03-23"),
    ("2022 repricing", "2021-12-31", "2022-12-30"),
    ("Spring 2025", "2025-02-19", "2025-04-08"),
)
# Percentage changes in equities, Treasury funds, gold and remaining funds.
SHOCKS = (
    ("Equity crash", -35, 6, 5, -10),
    ("Rate shock", -10, -15, -5, -8),
    ("Joint decline", -25, -12, -10, -15),
)


def _episode(days, values, start, end):
    if start < days[0] or end > days[-1]:
        return None
    require(start in days and end in days and start < end, "Missing stress boundary")
    first, last = days.index(start), days.index(end)
    peak = first
    worst = D(0)
    high = low = recovered = None
    for i in range(first+1, last+1):
        loss = 1-values[i]/values[peak]
        if loss > worst:
            worst, high, low = loss, peak, i
        if values[i] >= values[peak]:
            peak = i
    if low is not None:
        recovered = next((days[j] for j in range(low+1, len(days))
                          if values[j] >= values[high]), None)
        high, low = days[high], days[low]
    return dict(change=str(values[last]/values[first]-1), drawdown=str(worst),
                peak=high, trough=low, recovery=recovered)


def _shock(symbol, equities, equity, bonds, gold, other):
    if symbol == "BIL":
        return 0
    if symbol in ("IEF", "TLT", "SHY"):
        return bonds
    if symbol == "GLD":
        return gold
    return equity if symbol in equities else other


def analyze(panel, spec, result):
    """Use actual post-trade closing values including drift between rebalances."""
    spec = rotation_rules.validate(spec)
    require(result["policy"]["spec"] == spec, "Different stress settings")
    schedules = rotation_rules.build(panel, spec)
    require(result["orders"] == {day: {s: str(w) for s, w in order.items()}
                                 for day, order in schedules["strategy"].items()},
            "Different stress orders")
    days = result["days"]
    shocks = {name: {s: _shock(s, spec["equities"], *moves) for s in sorted(panel)}
              for name, *moves in SHOCKS}
    accounts = {}
    for name, schedule in schedules.items():
        rows = rotation_account.ledger(panel, schedule, spec["fee_bp"], spec=spec)
        saved = result["accounts"][name]
        require(saved["summary"]["ledger_sha256"] == digest(json_bytes(rows))
                and days == [r["date"] for r in rows]
                and saved["wealth"] == [r["wealth_usd"] for r in rows], "Different stress ledger")
        with localcontext(Context(prec=60)):
            values = list(map(D, saved["wealth"]))
            weights = {s: D(v["after_usd"])/values[-1] for s,v in rows[-1]["sleeves"].items()}
            require(abs(sum(weights.values())-1) < D("1e-36"), "Incomplete stress portfolio")
            scenarios = {key: str(sum(weights[s]*move for s,move in moves.items())/100)
                         for key,moves in shocks.items()}
            history = {key: _episode(days, values, start, end) for key,start,end in WINDOWS}
            accounts[name] = dict(weights={s: str(v) for s,v in weights.items()},
                                  history=history, scenarios=scenarios)
    return dict(as_of=days[-1], start=days[0], accounts=accounts, shocks_pct=shocks,
                research_authorized=False)


def _table(caption, headers, rows):
    def row(values, heading=False):
        cells = []
        for i,value in enumerate(values):
            text = escape(str(value))
            if heading or i == 0:
                scope = "col" if heading else "row"
                cells.append(f'<th scope="{scope}">{text}</th>')
            else:
                cells.append(f"<td>{text}</td>")
        return "<tr>"+"".join(cells)+"</tr>"
    return (f'<div tabindex="0" role="region" aria-label="{escape(caption)}"><table>'
            f'<caption>{escape(caption)}</caption><thead>{row(headers, True)}</thead>'
            f'<tbody>{"".join(row(r) for r in rows)}</tbody></table></div>')


def render(data):
    labels = dict(rotation_report.LABELS, strategy="Strategy")
    accounts = data["accounts"]
    parts = []
    for key,start,end in WINDOWS:
        title = f"{key} · {start} to {end}"
        if accounts["strategy"]["history"][key] is None:
            parts.append(f"<p>{title} · Outside full coverage</p>")
            continue
        rows = []
        for name,label in labels.items():
            h = accounts[name]["history"][key]
            recovery = h["recovery"] or ("Still below peak" if h["trough"] else "—")
            rows.append([label, f'{D(h["change"]):+.2%}', f'{D(h["drawdown"]):.2%}',
                         h["peak"] or "—", h["trough"] or "—", recovery])
        parts.append(_table(title, ["Account","Return","Max loss","Peak","Trough","Recovered"], rows))
    shocks = data["shocks_pct"]
    scenarios = _table("Estimated change", ["Scenario", *labels.values()],
                       [[key, *[f'{D(accounts[n]["scenarios"][key]):+.2%}' for n in labels]]
                        for key in shocks])
    assumptions = _table("Closing weights and assumed shocks", ["ETF", *labels.values(), *shocks],
                         [[s, *[f'{D(accounts[n]["weights"][s]):.2%}' for n in labels],
                           *[f"{moves[s]:+d}%" for moves in shocks.values()]]
                          for s in accounts["strategy"]["weights"]])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Portfolio stress</title>
<style>
:root{{color-scheme:light dark;font:16px/1.5 system-ui}}body{{margin:auto;padding:1rem;max-width:68rem}}
h1{{font-size:1.4rem}}h2{{font-size:1.2rem}}div{{overflow:auto;margin:1.2rem 0}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
td,th{{text-align:right;padding:.5rem;border-bottom:1px solid #8888;white-space:nowrap}}
th:first-child,caption{{text-align:left}}caption{{font-weight:bold}}
</style><main><h1>Portfolio stress</h1>
<h2>Hypothetical shocks at {escape(data["as_of"])}</h2>
<p>Each illustration applies one simultaneous price change to closing holdings after trades.
BIL stays flat. GLD uses the gold shock and IEF, TLT and SHY use Treasury shocks even if imported as equities. Other funds use the portfolio equity classification or the residual shock. Weights include drift. No further trading, fees, or probabilities are assumed.</p>{scenarios}{assumptions}
<h2>Historical windows</h2><p>Net close-to-close returns from the saved simulation.
Losses use peaks within each window. Recovery tracks the first return to that peak after the trough,
including later closes through {escape(data["as_of"])}. Coverage begins {escape(data["start"])}.</p>
{''.join(parts)}</main></html>"""
