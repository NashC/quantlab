"""Chronological replay on a complete, previously verified quarterly grid."""
from bisect import bisect_left
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from html import escape

from quantlab import momentum_report, momentum_verify, rotation_account, rotation_audit
from quantlab import rotation_dates, rotation_report, rotation_rules
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

TRAIN = 5


def _training(account, days, year, train=TRAIN):
    """Include entry charges on inception. Later windows inherit drift at the prior close."""
    start = bisect_left(days, str(year-train))
    stop = bisect_left(days, str(year))
    path = account["wealth"]
    initial = Fraction(path[start-1]) if start else Fraction(10000)
    require(initial > 0, "Invalid training baseline")
    previous = initial
    with localcontext(Context(prec=65)):
        for y in range(year-train, year):
            end = bisect_left(days, str(y+1), start, stop)
            require(end > start, "Incomplete training period")
            closing = Fraction(path[end-1])
            gain = closing / previous
            annual = 1 + D(account["summary"]["years"][str(y)])
            require(closing > 0 and annual.is_finite() and
                    abs(annual-D(gain.numerator)/gain.denominator) < max(1,annual)*D("1e-35"),
                    "Inconsistent training returns")
            previous, start = closing, end
    return previous / initial


def _rebase(panel, spec):
    """Give the audited ledger an exact unit baseline for the shorter calendar."""
    dates = rotation_dates.sessions(spec)
    result = {}
    with localcontext(Context(prec=70)):
        for symbol, rows in panel.items():
            subset = rows[-len(dates):]
            require([r["date"] for r in subset] == dates, "Different evaluation panel")
            base = D(subset[0]["total_index"])
            result[symbol] = [dict(r, total_index=format(D(r["total_index"])/base, ".50g"))
                              for r in subset]
            result[symbol][0].update(total_index="1", cash=None, split=None, total_return=None)
    return result


def evaluate(panel, cases):
    """Caller verifies the frozen grid, original pin and all receipts before selection."""
    return _evaluate(panel, cases, TRAIN, TRAIN, legacy=True)


def _winner(scores, *, legacy=False):
    # Preserve the original five-year receipt. Ignore numerical noise in matched reviews.
    best = max(scores)
    tolerance = 0 if legacy else max(1, best) * Fraction(1, 10**12)
    return next(i for i,score in enumerate(scores) if best-score <= tolerance)


def _evaluate(panel, cases, train, offset, *, legacy=False):
    require(type(train) is int and type(offset) is int and train in (3,5,7) and offset in (5,7) and train <= offset, "Invalid training window")
    require(isinstance(cases, list) and 2 <= len(cases) <= 144, "Use a complete grid of 2–144 cases")
    policy = cases[0]["policy"]
    base = rotation_rules.validate(policy["spec"])
    start, end = rotation_dates.years(base)
    require(end-start >= offset and base["frequency"] == "quarterly",
            "Choose quarterly trials spanning at least six complete years")
    full_days = rotation_dates.sessions(base)
    days = [d for d in full_days if d >= rotation_dates.entry(base)]
    require(policy["entry"] == days[0] and policy["through"] == days[-1]
            and policy["starting_cash_usd"] == "10000" and policy["schema"] == 3
            and policy["retrospective"] is True and policy["research_authorized"] is False
            and policy["controls"] == ["equal_hold", "equal_reset"], "Expected verified quarterly studies")
    require(set(panel) == {*base["symbols"], "BIL"}
            and all([r["date"] for r in rows] == full_days for rows in panel.values()),
            "Different walk-forward inputs")
    fills = [d for i,d in enumerate(days) if (i == 0 or days[i-1][:7] != d[:7])
             and d[5:7] in ("01","04","07","10")]
    fixed = ("symbols", "equities", "equity_cap_pct", "fee_bp", "frequency")
    specs = []
    for case in cases:
        s = rotation_rules.validate(case["policy"]["spec"])
        require(json_bytes(case["policy"]) == json_bytes(dict(policy, spec=s))
                and all(s[k] == base[k] for k in fixed) and rotation_dates.years(s) == (start,end)
                and case["days"] == days and sorted(case["orders"]) == fills
                and len(case["accounts"]["strategy"]["wealth"]) == len(days)
                and all(case["accounts"][k] == cases[0]["accounts"][k] for k in ("monthly","benchmark")),
                "Use matching sources, calendars, costs, universes, caps and controls")
        specs.append(s)
    require(len(set(map(json_bytes, specs))) == len(cases), "Repeated candidate settings")
    folds, orders = [], {}
    for y in range(start+offset, end+1):
        scores = [_training(c["accounts"]["strategy"], days, y, train) for c in cases]
        winner = _winner(scores,legacy=legacy)
        i = bisect_left(days, str(y))
        with localcontext(Context(prec=50)):
            growth = [str(D(v.numerator)/v.denominator-1) for v in scores]
        folds.append(dict(year=y, training_start=days[bisect_left(days, str(y-train))],
                          training_end=days[i-1], first_fill=days[i], trial=winner+1,
                          training_returns=growth))
        for d in fills:
            if d.startswith(str(y)):
                orders[d] = {k:D(v) for k,v in cases[winner]["orders"][d].items()}

    test = dict(base, start_year=start+offset, end_year=end)
    test_panel = _rebase(panel, test)
    test_days = days[bisect_left(days, str(start+offset)):]
    control = rotation_rules._weights(base, base["symbols"])
    schedules = dict(strategy=orders, monthly=dict.fromkeys(orders, control),
                     benchmark={test_days[0]:control})
    accounts = {}
    fee = base["fee_bp"]
    for key,schedule in schedules.items():
        # One continuous ledger charges actual transitions between winning rules.
        rows = rotation_account.ledger(test_panel, schedule, fee, spec=test)
        with localcontext(Context(prec=50)):
            summary = momentum_report._account("BIL", rows, test_days)
            momentum_verify.verify_summary("BIL", {str(fee):{key:rows}}, {str(fee):{key:summary}})
            risk = rotation_report.risk(rows)
            rotation_audit.risk(rows, risk)
        accounts[key] = dict(summary=summary, risk=risk)
    return dict(schema=1, retrospective=True, research_authorized=False, unseen=False,
                training_years=train, start=test_days[0], through=test_days[-1],
                bundle_sha256=policy["bundle_sha256"], specs=specs, folds=folds,
                orders_sha256=digest(json_bytes(orders)), accounts=accounts)


def render(result):
    """Self-contained, script-free frame for the verified historical replay."""
    rows, folds = [], []
    for key,label in (("strategy","Selected rule"),("monthly","Quarterly reset"),("benchmark","Hold")):
        m = result["accounts"][key]["summary"]
        rows.append(f'<tr><th>{label}</th><td>{D(m["cagr"]):.2%}</td><td>{D(m["max_drawdown"]):.2%}</td>'
                    f'<td>${D(m["cost_usd"]):,.2f}</td><td>${D(m["ending_wealth_usd"]):,.2f}</td></tr>')
    for f in result["folds"]:
        year, trial = str(f["year"]), f["trial"]
        s = result["specs"][trial-1]
        label = f'#{trial} · Top {s["top_n"]} · {s.get("allocation","equal").replace("_"," ")} · {s["lookback"]} sessions'
        if s.get("defense","none") != "none":
            label += " · " + s["defense"] + (f' {s["target_pct"]}%' if "target_pct" in s else "")
        cells = "".join(f'<td>{D(result["accounts"][k]["summary"]["years"][year]):.2%}</td>'
                        for k in ("strategy","monthly","benchmark"))
        folds.append(f'<tr><th>{year}</th><td>{f["training_start"]} – {f["training_end"]}</td>'
                     f'<td>{escape(label)}</td><td>{D(f["training_returns"][trial-1]):.2%}</td>{cells}</tr>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Historical walk-forward</title><style>
:root{{color-scheme:light dark;font:16px/1.5 system-ui}}body{{margin:auto;max-width:70rem;padding:1rem}}
div{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{padding:.55rem;text-align:right;white-space:nowrap;border-bottom:1px solid #8888}}th:first-child{{text-align:left}}
h1{{font-size:1.4rem}}</style><main><h1>Historical walk-forward</h1>
<p>Previously examined data · Exploratory only. Each January selects the best cumulative net growth over the previous five full years
from {len(result["specs"])} trials. Ties follow frozen trial order. The chosen rule updates weights quarterly through December.</p>
<p>{result["start"]} – {result["through"]} · $10,000 at entry · {result["specs"][0]["fee_bp"]} bp per dollar traded.
Positions carry through year boundaries. Switching costs are included.</p>
<div tabindex="0" role="region" aria-label="Performance"><table><thead><tr><th>Portfolio</th><th>CAGR</th><th>Maximum loss</th>
<th>Fees</th><th>Final value</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<h2>Annual selections and test returns</h2><div tabindex="0" role="region" aria-label="Annual folds"><table>
<thead><tr><th>Test year</th><th>Training dates</th><th>Selected trial</th><th>Training growth</th>
<th>Selected</th><th>Reset</th><th>Hold</th></tr></thead><tbody>{''.join(folds)}</tbody></table></div>
<p>Training returns use continuously tracked trial accounts. Overlapping windows and earlier exploration limit what this comparison can establish.</p></main></html>"""


def windows(panel, cases):
    """Compare training lengths on identical dates after replay of all grid receipts."""
    require(isinstance(cases, list) and 2 <= len(cases) <= 144, "Use a complete grid of 2–144 cases")
    first, last = rotation_dates.years(cases[0]["policy"]["spec"])
    lengths = (3, 5, 7) if last-first >= 7 else (3, 5)
    runs = [_evaluate(panel, cases, n, lengths[-1]) for n in lengths]
    reference = runs[0]
    for run in runs[1:]:
        require(all(run[k] == reference[k] for k in ("start", "through", "bundle_sha256"))
                and all(run["accounts"][k] == reference["accounts"][k]
                        for k in ("monthly", "benchmark")), "Different matched window controls")

    def performance(label, account):
        m = account["summary"]
        return (f'<tr><th>{escape(label)}</th><td>{D(m["cagr"]):.2%}</td>'
                f'<td>{D(m["max_drawdown"]):.2%}</td><td>${D(m["cost_usd"]):,.2f}</td>'
                f'<td>${D(m["ending_wealth_usd"]):,.2f}</td></tr>')

    rows = [performance(f"{r['training_years']} years", r["accounts"]["strategy"]) for r in runs]
    rows.extend([performance("Quarterly reset", reference["accounts"]["monthly"]),
                 performance("Hold", reference["accounts"]["benchmark"])])
    headers = "".join(f"<th>{n} years</th>" for n in lengths)
    folds = []
    for group in zip(*(r["folds"] for r in runs), strict=True):
        year = group[0]["year"]
        require(all(f["year"] == year and f["training_end"] < f["first_fill"] for f in group),
                "Mismatched annual selections")
        cells = "".join(f'<td>#{f["trial"]} · {f["training_start"]} – {f["training_end"]}</td>'
                        for f in group)
        folds.append(f'<tr><th>{year}</th>{cells}</tr>')
    limit = "" if 7 in lengths else "<p>Seven-year training requires at least eight full years.</p>"
    return f"""<section><h2>Matched training windows</h2>
<p>{reference["start"]} – {reference["through"]} · $10,000 at entry · {reference["specs"][0]["fee_bp"]} bp per dollar traded.
All accounts start fresh on the same date. Positions carry across years and include switching costs.</p>
{limit}<div tabindex="0" role="region" aria-label="Matched results"><table>
<thead><tr><th>Training or control</th><th>CAGR</th><th>Maximum loss</th><th>Fees</th><th>Final value</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p>Each January selects the highest prior cumulative net growth among {len(cases)} continuously tracked trials.
Differences within 10⁻¹² times the larger of one and the best growth multiple are ties. Frozen trial order breaks ties. Cells show the trial number and its training dates.</p>
<div tabindex="0" role="region" aria-label="Matched selections"><table>
<thead><tr><th>Test year</th>{headers}</tr></thead><tbody>{''.join(folds)}</tbody></table></div>
<p>Retrospective sensitivity only. The windows overlap and reuse examined data.
Selecting a training length here would require separate unseen validation.</p></section>"""
