"""One question per page, derived only from an in-process verified handoff."""

from decimal import Decimal
from html import escape
from pathlib import Path

from quantlab.study_bridge import comparison_gap, q2_direction_changes, validate_card

_TITLES = {"Q1": "Treasury substitution", "Q2": "Equity exposure"}
_ARMS = {"candidate": "60 / 20 / 20", "passive": "80 / 0 / 20", "defensive": "60 / 0 / 40", "equity": "100 / 0 / 0"}
_MIXES = {"spy40": "40 / 60", "spy60": "60 / 40", "spy80": "80 / 20", "spy100": "100 / 0"}


def _headline(card):
    result = card["result"]
    if not result:
        return "No score", card["next_step"]
    if card["question"] == "Q1":
        relief, cost = comparison_gap(result["results"]["5"]["portfolios"], "candidate", "passive")
        decision = result["decision"]
        passed = relief >= Decimal(".05") and cost <= Decimal(".01")
        if ((relief, cost) != (Decimal(decision["drawdown_relief"]), Decimal(decision["growth_cost"]))
                or decision["status"] != ("worth_observation" if passed else "keep_passive")):
            raise ValueError("Recorded decision differs from primary results")
        return ("Consider prospective observation" if passed else "Keep the passive baseline",
                "The primary comparison needs at least 5 pp of loss relief at no more than 1 pp of annual "
                "growth cost. Only the 5 bp case decides. The test uses unrounded values.")
    if card["status"] == "REVIEW":
        notes = []
        changes = q2_direction_changes(result)
        if changes:
            notes.append("The price paths disagree on " + " and ".join(changes) + " for 60% versus 80% SPY.")
        flagged = [label for k, label in _MIXES.items() if result["sensitivity"][k]["review"]]
        if flagged:
            notes.append("Investigate the price sensitivity flags for " + ", ".join(flagged) + ".")
        return "Decision withheld", " ".join(notes)
    return "Descriptive comparison", "Compare 60% with 80% SPY on both price paths. No allocation rule was set."


def _recovery(detail):
    if detail is None:
        return "No loss"
    days = detail["days_from_trough"]
    end = detail["recovery"]
    return (f'{days} d · {escape(end)}' if end else f'Open · {days} d')


def _table(title, rows, *, drawdowns=None):
    treasury = drawdowns is not None
    labels, base = (_ARMS, "passive") if treasury else (_MIXES, "spy80")
    if rows.keys() != labels.keys():
        raise ValueError("Incomplete comparison")
    lines = []
    for key, label in labels.items():
        row = rows[key]
        relief, cost = comparison_gap(rows, key, base)
        difference = ("—", "—") if key == base else (f"{relief*100:+.3f}", f"{cost*100:+.3f}")
        dd = drawdowns[key] if treasury else row["drawdown"]
        amounts = (f"${Decimal(row['ending_wealth_usd']):,.2f}", f"{Decimal(row['cagr']):.3%}",
                   f"{Decimal(row['max_drawdown']):.3%}", _recovery(dd),
                   f"${Decimal(row['fees_usd'] if treasury else row['cost_usd']):,.2f}", *difference)
        values = "".join(f"<td>{value}</td>" for value in amounts)
        lines.append(f'<tr><th scope="row">{label}{" · Base" if key == base else ""}</th>{values}</tr>')
    head = ("SPY / IEF / BIL" if treasury else "SPY / BIL", "Ending wealth", "CAGR", "Max loss",
            "Recovery", "Cost", "Relief (pp)", "Growth cost (pp)")
    columns = "".join(f'<th scope="col">{k}</th>' for k in head)
    return f"""<section><h2>{title}</h2><p class="scroll-note">Scroll across to see all metrics.</p>
    <div class="scroll" role="region" aria-label="{title}" tabindex="0">
    <table><thead><tr>{columns}</tr></thead><tbody>{''.join(lines)}</tbody></table></div></section>"""


def render(card):
    validate_card(card)
    question, scope, result = card["question"], card["scope"], card["result"]
    title, note = _headline(card)
    synthetic = card["synthetic"]
    badge = "Synthetic rehearsal · Invented prices" if synthetic else "Private retrospective study"
    tables, evidence = "", ""
    if result is not None:
        if question == "Q1":
            for fee, label in (("5", "Primary"), ("15", "Sensitivity")):
                case = result["results"][fee]
                tables += _table(label + " · " + fee + " bp", case["portfolios"],
                                 drawdowns=case["diagnostics"]["drawdowns"])
            decision = result["decision"]
            evidence = (f'<p>Exact loss relief · {escape(decision["drawdown_relief"])}<br>'
                        f'Exact growth cost · {escape(decision["growth_cost"])} (fractions)</p>')
        else:
            tables = _table("Primary prices · 5 bp", result["summary"]) + _table(
                "Reference prices · 5 bp", result["reference"])
        evidence += f'<p><a href="{question}.json">Original result and ledger hashes</a></p>'
    css = Path(__file__).with_name("history_dashboard.css").read_text()
    limits = ("Adjusted prices include distributions. No cash payment is added again." if question == "Q1" else
              "Each price path reinvests the same reviewed distributions once on the ex-date.")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>{question} · {_TITLES[question]}</title><style>{css}
    section{{padding:var(--pad)}} h2{{margin-bottom:10px}} .scroll{{overflow:auto}}
    table{{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap}}
    th,td{{padding:11px 8px;border-bottom:1px solid var(--rule)}} th:first-child{{text-align:left}}
    thead th{{color:var(--muted);font-size:13px}}
    th:first-child{{position:sticky;left:0;background:var(--panel)}}
    .scroll-note{{display:none;color:var(--muted);font-size:13px}}
    @media(max-width:850px){{.scroll-note{{display:block}}}} .call{{border-left:4px solid var(--accent)}}
    .flag{{color:var(--warning)}} footer{{margin:18px 0}} h1{{margin-bottom:6px}}
    @media print{{.scroll-note{{display:none}} main{{width:100%;margin:0}} table{{font-size:9px}} th,td,thead th{{font-size:9px;padding:4px}}
    section{{break-inside:avoid;margin:10px 0;padding:8px}} .scroll{{overflow:visible}}}}
    </style></head><body><main>
    <header><div class="brand"><strong>QuantLab</strong><a href="index.html#{question}">Back to workspace</a></div>
    <p class="flag">{badge} · {card['status'].replace('_',' ')}</p><h1>{question} · {_TITLES[question]}</h1>
    <p>{escape(scope['start'])} to {escape(scope['through'])} · Buy and hold · $10,000 initial cash</p></header>
    <section class="call"><h2>{title}</h2><p>{escape(note)}</p></section>{tables}
    <footer><p>Weights are initial percentages. Relief and growth cost are the baseline’s maximum loss and
    annualized growth minus each portfolio’s values, in percentage points. Recovery counts calendar days
    from the worst trough to the prior peak. Open losses are measured through the last close.</p>
    <p>{limits} Compare rows within each table only. Results exclude taxes and actual execution effects.
    This report grants no approval.</p>
    <details><summary>Source and precision</summary>{evidence}
    <p>Revision · {escape(card['revision'])}<br>Handoff · {card['fingerprint']}</p></details></footer>
    </main></body></html>"""
