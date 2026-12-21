"""Reconcile strategy P&L and realized variance contributions to a rotation ledger."""
from decimal import Context, Decimal as D, localcontext
from html import escape

from quantlab import rotation_account, rotation_rules
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

_INITIAL = D(10000)


def analyze(panel, spec, result):
    """Rebuild an audited ledger and bind attribution to the exact saved strategy."""
    spec = rotation_rules.validate(spec)
    require(result["policy"]["spec"] == spec, "Attribution settings differ")
    schedule = rotation_rules.build(panel, spec)["strategy"]
    orders = {date: {s: str(w) for s, w in holdings.items()} for date, holdings in schedule.items()}
    require(result["orders"] == orders, "Attribution schedule differs")
    rows = rotation_account.ledger(panel, schedule, spec["fee_bp"], spec=spec)
    account = result["accounts"]["strategy"]
    summary = account["summary"]
    days = [row["date"] for row in rows]
    require(result["days"] == days and account["wealth"] == [r["wealth_usd"] for r in rows]
            and account["drawdown"] == [r["drawdown"] for r in rows]
            and summary["ledger_sha256"] == digest(json_bytes(rows)), "Different strategy ledger")
    with localcontext(Context(prec=60)):
        data = _attribute(rows, D(spec["fee_bp"])/10000)
        for key in ("ending_wealth_usd", "cost_usd", "max_drawdown"):
            require(abs(D(summary[key])-D(data[key])) < max(D(1), D(data[key]))*D("1e-38"), "Different strategy summary")
        require(abs(D(account["risk"]["volatility"]) - D(data["volatility"])) < D("1e-35"),
                "Different strategy volatility")
        return dict(data, html=_render(data))


def _attribute(rows, rate):
    names = sorted(rows[0]["sleeves"])
    levels = [_INITIAL] + [D(r["wealth_usd"]) for r in rows]
    losses = [D(r["drawdown"]) for r in rows]
    worst = max(losses)
    bottom = losses.index(worst) + 1 if worst else 0
    # Last equal peak before the first maximum loss. Entry fees can create a drawdown.
    peak = max(range(bottom + 1), key=lambda i: (levels[i], i))
    recovered = next((r["date"] for i, r in enumerate(rows[bottom:], bottom + 1)
                      if levels[i] >= levels[peak]), None) if worst else None
    gross = dict.fromkeys(names, D(0))
    fees = gross.copy()
    loss_net = gross.copy()
    held = gross.copy()
    series = {s: [] for s in names}
    changes = []
    for i, row in enumerate(rows, 1):
        total = cost = D(0)
        for s in names:
            sleeve = row["sleeves"][s]
            # A sale transfers capital between funds and generates no contribution itself.
            gain = D(sleeve["marked_usd"]) - held[s]
            fee = abs(D(sleeve["trade_usd"])) * rate
            net = gain - fee
            gross[s] += gain
            fees[s] += fee
            total += net
            cost += fee
            if peak < i <= bottom:
                loss_net[s] += net
            series[s].append(net / levels[i-1])
            held[s] = D(sleeve["after_usd"])
        require(abs(total - (levels[i]-levels[i-1])) < levels[i]*D("1e-38")
                and abs(cost-D(row["cost_usd"])) < levels[i]*D("1e-38"),
                "Unreconciled daily attribution")
        changes.append(total / levels[i-1])
    mean = sum(changes)/len(rows)
    centered = [v-mean for v in changes]
    variance_sum = sum(v*v for v in centered)
    volatility = (variance_sum * 252 / (len(rows)-1)).sqrt()
    require(abs(sum(loss_net.values()) - (levels[bottom]-levels[peak])) < levels[peak]*D("1e-35")
            and abs(sum(gross.values()) - sum(fees.values()) - (levels[-1]-_INITIAL))
            < max(levels)*D("1e-35"), "Unreconciled cumulative attribution")
    funds = {}
    for s, values in series.items():
        share = None
        if variance_sum:
            average = sum(values)/len(rows)
            share = str(sum((v-average)*d for v, d in zip(values, centered, strict=True))/variance_sum)
        funds[s] = dict(gross_usd=str(gross[s]), cost_usd=str(fees[s]), net_usd=str(gross[s]-fees[s]),
                        drawdown_net_usd=str(loss_net[s]), variance_share=share)
    if variance_sum:
        shares = [D(fund["variance_share"]) for fund in funds.values()]
        require(abs(sum(shares)-1) <= D("1e-32")*max(D(1),sum(map(abs,shares))),
                "Unreconciled variance contributions")
    return dict(funds=funds, cost_usd=str(sum(fees.values())), ending_wealth_usd=str(levels[-1]),
                volatility=str(volatility), max_drawdown=str(worst),
                peak=rows[peak-1]["date"] if peak else None, trough=rows[bottom-1]["date"] if bottom else None,
                recovered=recovered, start=rows[0]["date"], through=rows[-1]["date"])


def _render(data):
    def money(amount):
        amount = D(amount)
        if abs(amount) < D("0.005"):
            amount = D(0)
        return f"${amount:,.2f}" if amount >= 0 else f"−${-amount:,.2f}"

    window = "No drawdown."
    if data["trough"]:
        window = (f'Worst loss {D(data["max_drawdown"]):.2%} from {data["peak"] or "initial capital"} '
                  f'to {data["trough"]}. ' + (f'Recovered {data["recovered"]}.' if data["recovered"]
                                              else 'Still below the peak at the final close.'))
    fields = ["gross_usd", "cost_usd", "net_usd", "drawdown_net_usd"]
    html = []
    for symbol, fund in data["funds"].items():
        share = "—" if fund["variance_share"] is None else f'{D(fund["variance_share"]):.1%}'
        amounts = "".join(f"<td>{money(fund[key])}</td>" for key in fields)
        html.append(f'<tr><th scope="row">{escape(symbol)}</th>{amounts}<td>{share}</td></tr>')
    totals = "".join(f"<td>{money(sum(D(f[key]) for f in data['funds'].values()))}</td>" for key in fields)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Strategy attribution</title>
<style>
:root{{color-scheme:light dark;font:16px/1.5 system-ui}}body{{margin:1rem auto;padding:0 1rem;max-width:70rem}}
h1{{font-size:1.4rem}}div{{overflow:auto}}table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
td,th{{text-align:right;padding:.6rem;border-bottom:1px solid #8887;white-space:nowrap}}
th:first-child{{text-align:left}}tfoot{{font-weight:bold}}caption{{text-align:left;font-weight:600}}
</style><main><h1>Strategy attribution</h1>
<p>{escape(data["start"])} to {escape(data["through"])} · Final value {money(data["ending_wealth_usd"])}
 · Annualized volatility {D(data["volatility"]):.2%}</p><p>{escape(window)}</p>
<div tabindex="0" role="region" aria-label="Attribution by fund"><table><caption>Contributions in USD and share of variance</caption>
<thead><tr><th scope="col">ETF</th><th scope="col">Gross gain</th><th scope="col">Fees</th>
<th scope="col">Net gain</th><th scope="col">During worst loss</th><th scope="col">Risk share</th></tr></thead>
<tbody>{''.join(html)}</tbody><tfoot><tr><th scope="row">Total</th>{totals}<td>{'100%' if D(data['volatility']) else '—'}</td></tr></tfoot></table></div>
<p>Net gains include reinvested distributions and deduct trading fees. The worst-loss column shows the net change
from peak to trough. Display rounding may affect totals.</p>
<p>Risk share measures each fund’s contribution to variance of daily net returns. Negative values indicate
an offset to portfolio fluctuations. A dash means the portfolio had zero variance.</p></main></html>"""
