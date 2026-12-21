"""P54 · Audit saved comparison ledgers and render an offline batch."""
from datetime import date
from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab import batch_plan, explore_audit, explore_variants
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require


def _account(report, arm, name):
    result = report["result"]
    rows = result["ledgers"][arm]
    days = report["common_sessions"]
    metric = result["summary"][arm]
    config = report["config"]
    cash = D(config["starting_cash_usd"])
    peak = wealth = cash
    worst = turnover = fees = bills = D(0)
    high = start = -1
    trough = recovery = None
    annual = {}
    require([row["date"] for row in rows] == days
            and digest(json_bytes(rows)) == metric["ledger_sha256"], "Changed batch ledger")
    for i, row in enumerate(rows):
        year = days[i][:4]
        annual.setdefault(year, [wealth, wealth])
        wealth = D(row["wealth_usd"])
        annual[year][1] = wealth
        if wealth >= peak:
            if recovery is None and trough is not None:
                recovery = i
            peak, high = wealth, i
        loss = 1 - wealth / peak
        if loss > worst:
            worst, start, trough, recovery = loss, high, i, None
        traded = sum(abs(D(s["trade_usd"])) for s in row["sleeves"].values())
        fees += traded * D(config["fee_bp"]) / 10000
        turnover += traded / D(row["wealth_before_costs_usd"])
        if "BIL" in row["sleeves"]:
            bills += D(row["sleeves"]["BIL"]["after_usd"]) / wealth
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
    growth = wealth / cash - 1
    checks = dict(total_return=growth, ending_wealth_usd=wealth, max_drawdown=worst,
                  cost_usd=fees, turnover=turnover)
    if elapsed >= 365:
        checks["cagr"] = (wealth / cash) ** (D("365.25") / elapsed) - 1
    for key, value in checks.items():
        explore_audit._match(metric[key], value, key)
    span, closed = 0, "—"
    if trough is not None:
        span = (recovery if recovery is not None else len(days)-1) - start
        closed = days[recovery] if recovery is not None else "Open"
    row = (name, f"{growth:.2%}", f'{checks["cagr"]:.2%}' if elapsed >= 365 else "—",
           f"{worst:.2%}", span, closed, f"{turnover:.2%}", f"${fees:,.2f}", f"{bills/len(rows):.2%}")
    return row, {y:end / begin - 1 for y,(begin,end) in annual.items()}


def render(identifier, plan, reports):
    with localcontext(Context(prec=80)):
        return _render(identifier, plan, reports)


def _render(identifier, plan, reports):
    settings = batch_plan.validate(plan)
    require(reports and len(reports) == len(settings), "Incomplete batch")
    first = reports[0]
    profiles, results, gaps, pins = [], [], [], []
    baseline = reference = None
    issues = list(first["limitations"])
    for symbol, info in first["instruments"].items():
        issues.extend(f"{symbol} · {msg}" for k in ("blockers","warnings") for msg in info[k])
    for i, (report, request, (config, addresses, sessions)) in enumerate(
            zip(reports, plan["variants"], settings, strict=True)):
        require(report["research_authorized"] is False and report["variant"] == request
                and report["config"] == config and sorted(report["instruments"]) == addresses
                and (report["start"],report["through"]) == (sessions[0],sessions[-1])
                and all(report[k] == first[k] for k in ("checkpoint","dataset_sha256","state",
                                                         "common_sessions","instruments","provenance")),
                "Inconsistent batch inputs")
        name = request["name"]
        pins.append((name, explore_variants.identifier(report)))
        for arm in (("portfolio",) if i else ("benchmark","portfolio")):
            spec = request[arm]
            profiles.append((name if arm == "portfolio" else "Benchmark",
                             spec["frequency"].replace("_"," "),
                             ", ".join(f"{s} {w}%" for s,w in sorted(spec["weights"].items()))))
        blocked = any(v["blockers"] for v in report["instruments"].values())
        if blocked:
            require(report["state"] == "BLOCKED" and "result" not in report, "Blocked score")
            continue
        require(report["state"] == "EXPLORATORY" and report["common_sessions"] == sessions
                and digest(json_bytes(report["result"])) == report["result_sha256"], "Changed batch result")
        control = report["result"]["ledgers"]["benchmark"]
        if not i:
            baseline = control
            row, reference = _account(report,"benchmark","Benchmark")
            results.append(row)
        require(control == baseline, "Different benchmark ledger")
        row, years = _account(report,"portfolio",name)
        results.append(row)
        gaps.extend((name,year,f"{r:.2%}",f"{reference[year]:.2%}",f"{100*(r-reference[year]):+.3f}")
                    for year,r in years.items())
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    score = "<h2>Blocked · no scores</h2>"
    if results:
        score = _table("Results", ["Case","Return","CAGR","Max loss","Sessions","Recovery",
                                    "Turnover","Costs","Mean BIL"], results)
        score += """<p>Sessions run from the high to recovery or the last close for the deepest
        drawdown. Mean BIL averages closing exposure. CAGR requires at least 365 days.</p>
        <h2>Calendar returns</h2><p>First and last years may be partial. Gaps subtract the
        benchmark in percentage points.</p>"""
        score += _table("Periods", ["Case","Year","Return","Benchmark","Gap pp"], gaps)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Batch comparison · QuantLab</title><style>{css}
    main{{overflow-wrap:anywhere}}.metrics{{margin:0}}td,th{{white-space:nowrap}}
    p{{color:var(--dim)}}section{{margin-bottom:1rem}}</style></head><body><main>
    <p>Exploratory · {len(reports)} variants · {escape(first["start"])} to {escape(first["through"])}</p>
    <h1>{escape(plan["question"])}</h1>
    <p>Vintage {escape(str(first["checkpoint"]["vintage"]))} · {first["checkpoint"]["responses"]:,} receipts ·
    ${D(first["config"]["starting_cash_usd"]):,.2f} initial · {D(first["config"]["fee_bp"])} bp per leg</p>
    <section>{score}</section><section><h2>Settings</h2>
    {_table("Settings", ["Case","Schedule","Target weights"],profiles)}
    <ul>{"".join(f"<li>{escape(msg)}</li>" for msg in issues)}</ul></section>
    <section><h2>Reproduction</h2><p>Batch <code>{escape(identifier)}</code></p>
    <p>Dataset <code>{escape(first["dataset_sha256"])}</code></p>
    {_table("Receipts", ["Case","Run SHA-256"],pins)}</section></main></body></html>"""
