"""Replay fixed signals with one change at a time to the cost per traded dollar."""
from decimal import Context, Decimal as D, localcontext

from quantlab import momentum_report, momentum_verify, rotation_account, rotation_audit
from quantlab import rotation_report, rotation_rules
from quantlab.historian import require


def analyze(panel, spec, result):
    require(rotation_rules.validate(spec) == result["policy"]["spec"], "Different fee settings")
    orders = rotation_rules.build(panel, spec)
    days = result["days"]
    rotation_audit.schedules(panel, spec, orders, days[0])
    require(result["orders"] == {day:{k:str(w) for k,w in weights.items()}
                                 for day,weights in orders["strategy"].items()}, "Changed targets")
    base = spec["fee_bp"]
    cases = []
    with localcontext(Context(prec=50)):
        for fee in sorted({0, 5, 10, 25, base}):
            metrics = {}
            for name, schedule in orders.items():
                rows = rotation_account.ledger(panel, schedule, fee, spec=dict(spec, fee_bp=fee))
                require([r["date"] for r in rows] == days, "Different fee dates")
                m = momentum_report._account("BIL", rows, days)
                momentum_verify.verify_summary("BIL", {str(fee):{name:rows}}, {str(fee):{name:m}})
                if fee == base:
                    saved = result["accounts"][name]
                    require(m == saved["summary"] and
                            [r["wealth_usd"] for r in rows] == saved["wealth"] and
                            [r["drawdown"] for r in rows] == saved["drawdown"],
                            "Different saved fee baseline")
                metrics[name] = {k:m[k] for k in ("ending_wealth_usd","cost_usd","cagr","max_drawdown")}
                metrics[name]["drag"] = str(D((cases[0]["metrics"][name] if cases else m)
                                              ["ending_wealth_usd"])-D(m["ending_wealth_usd"]))
            cases.append(dict(fee=fee,metrics=metrics))
    return dict(saved_bp=base,cases=cases, research_authorized=False)


def render(data):
    rows = []
    for case in data["cases"]:
        rate = str(case["fee"]) + (" (saved)" if case["fee"] == data["saved_bp"] else "")
        for k,label in dict(rotation_report.LABELS,strategy="Strategy").items():
            m = case["metrics"][k]
            rows.append(f'<tr><td>{rate}</td><td>{label}</td><td>{D(m["cagr"]):.2%}</td>'
                        f'<td>{D(m["max_drawdown"]):.2%}</td><td>{D(m["ending_wealth_usd"]):,.2f}</td>'
                        f'<td>{D(m["cost_usd"]):,.2f}</td><td>{D(m["drag"]):,.2f}</td></tr>')
    return """<section><h2>Cost sensitivity</h2>
<p>Fixed targets and dates. Fees apply to purchases and sales, including entry.
Drag measures the difference in ending USD against zero fees, including compounding.</p>
<div style="overflow:auto"><table><thead><tr><th>Fee (bp)</th><th>Account</th><th>CAGR</th>
<th>Max loss</th><th>Ending USD</th><th>Fees USD</th><th>Drag USD</th></tr></thead>
<tbody>""" + "".join(rows) + "</tbody></table></div></section>"
