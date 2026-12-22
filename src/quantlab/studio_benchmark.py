"""Retrospective fixed-weight control on the saved study calendar."""
from decimal import Context, Decimal as D, localcontext
from html import escape

from quantlab import momentum_report, momentum_verify, rotation_account, rotation_rules
from quantlab.historian import require


def compare(panel, result, weights_bp):
    spec = rotation_rules.validate(result["policy"]["spec"])
    require(type(weights_bp) is dict and set(weights_bp) == set(panel) == {*spec["symbols"], "BIL"}
            and all(type(x) is int and 0 <= x <= 10000 for x in weights_bp.values())
            and sum(weights_bp.values()) == 10000, "Enter weights totaling exactly 100%")
    require(sum(weights_bp[s] for s in spec["equities"]) <= spec["equity_cap_pct"]*100,
            "Benchmark exceeds the saved equity cap")
    days = result["days"]
    fee = spec["fee_bp"]
    with localcontext(Context(prec=50)):
        w = {k:D(v)/10000 for k,v in weights_bp.items()}
        orders = dict.fromkeys(result["orders"],w)
        require(orders.keys() == rotation_rules.build(panel,spec)["strategy"].keys(),
                "Different benchmark fill schedule")
        rows = rotation_account.ledger(panel,orders,fee,spec=spec)
        require([r["date"] for r in rows] == days,"Different benchmark dates")
        m = momentum_report._account("BIL", rows, days)
        momentum_verify.verify_summary("BIL",{str(fee):{"custom":rows}},{str(fee):{"custom":m}})
        saved = result["accounts"]["strategy"]["summary"]
        return dict(targets=weights_bp.copy(), fee=fee, resets=len(orders), start=days[0],
                    end=days[-1], custom=m, strategy=saved, research_authorized=False)


def render(data):
    targets = " · ".join(f"{escape(k)} {v/100:.2f}%" for k,v in sorted(data["targets"].items()) if v)
    rows = []
    for key in ("strategy","custom"):
        m = data[key]
        rows.append(f'<tr><th>{key.title()}</th><td>{D(m["cagr"]):.2%}</td>'
                    f'<td>{D(m["max_drawdown"]):.2%}</td><td>{D(m["cost_usd"]):,.2f}</td>'
                    f'<td>{D(m["ending_wealth_usd"]):,.2f}</td></tr>')
    return f"""<section><h2>Fixed-weight comparison</h2><p>{targets}</p>
<p>{data["start"]} to {data["end"]} · {data["resets"]} scheduled fills including entry ·
{data["fee"]} bp per traded dollar. Both start at $10,000. Weights drift between fills.
This retrospective comparison leaves the saved result unchanged.</p>
<table><thead><tr><th>Account</th><th>CAGR</th><th>Max loss</th><th>Fees USD</th>
<th>Ending USD</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>"""
