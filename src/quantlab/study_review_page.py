"""Offline summary for a freshly computed study evidence review."""

from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes


def _table(headings, rows):
    def cells(values, tag):
        return "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in values)

    body = "".join(f"<tr>{cells(row, 'td')}</tr>" for row in rows)
    if not body:
        return "<p>No entries.</p>"
    return (f'<div class="scroll"><table><thead><tr>{cells(headings, "th")}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _route(label, route, workspace):
    status = route["status"]
    color = "blocked" if status == "BLOCKED" else "pass"
    issues = [item["reason"] + (" · " + ", ".join(item["dates"]) if item["dates"] else "")
              for item in route["findings"]]
    issues.extend("Additional review · " + hold for hold in route["review_holds"])
    details = ("<details><summary>Evidence to review</summary><ul>" +
               "".join(f"<li>{escape(line)}</li>" for line in issues) + "</ul></details>") if issues else ""
    question = label[:2]
    anchor = f' id="{question}"' if workspace else ""
    back = f'<a href="index.html#{question}">Back to {question}</a>' if workspace else ""
    return f"""<article{anchor}><div class="heading"><h3>{label}</h3>
      <span class="state {color}">{escape(status.replace('_', ' '))}</span></div>
      <p>Data qualification · {escape(route['qualification_status'])}</p>
      <p>Review items · {', '.join(map(str, route['priority_ids'])) or 'None'}</p>
      <p>{escape(route['next_step'])}</p>{details}{back}</article>"""


def render(result, *, workspace=False):
    css = Path(__file__).with_name("history_dashboard.css").read_text()
    panel = result["treasury"]["panel"]
    treasury = result["treasury_preflight"]
    labels = {"treasury": "Q1", "fixed_spy_bil": "Q2"}
    queue = _table(["Order", "Study", "Scope", "Finding", "Next check"],
                   ((r["priority"], " + ".join(labels[k] for k in r["routes"]), r["scope"], r["issue"],
                     r["retry_when"]) for r in result["priorities"]))
    splits = result["splits"]
    coverage = _table(["ETF", "Primary gaps", "Combined gaps", "Split dates", "No split reported"],
                      ((s, treasury["funds"][s]["uncovered_sessions"]["splits"], row["unverified_sessions"],
                        row["event_sessions"], row["no_split_sessions"]) for s, row in sorted(splits["funds"].items())))
    if result["cash"] is None:
        cash = "<p>Staged dividend comparison omitted. Supply both inventories to include it.</p>"
    else:
        rows = result["cash"]["findings"]
        values = _table(["ETF", "Ex-date", "Issuer USD", "Staged USD", "Finding", "Absolute daily effect (bp)"],
                        ((r["symbol"], r["date"], r["cash"]["independent"], r["cash"]["reported"] or "Missing",
                          r["classification"].replace("_", " "), r["absolute_impact_bp"]) for r in rows))
        models = _table(["ETF", "Staged prices outside tolerance", "EODHD intervals excluding issuer cash",
                         "Unbounded reference dates"],
                        ((symbol, fund["adjustment_check"]["outside"], len(fund["reference_issuer_excluded"]),
                          len(fund["reference_unbounded"])) for symbol, fund in sorted(result["cash"]["funds"].items())))
        cash = f"""<p>Largest absolute daily return difference across the two price feeds, holding prices
        fixed within each comparison. A missing payment is omitted only in the alternative scenario.</p>
        <details><summary>Check the adjustment model on all distribution dates</summary>{models}
        <p>Incompatibility with a model alone cannot establish which source is correct.</p></details>
        <details><summary>Review {len(rows)} distribution differences</summary>{values}</details>"""
    quotes = result["quotes"]["findings"]
    prices = _table(["ETF", "Session", "Exposure", "High / low gap (bp)", "Reinvestment spread (bp)"],
                    ((r["symbol"], r["date"], r["kind"], r["high_over_low_gap_bp"],
                      r["reinvestment_spread_bp"] or "—") for r in quotes))
    rehearsal = result["rehearsal"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>QuantLab · ETF study review</title><style>{css}
    section {{padding:var(--pad)}} h2 {{margin-bottom:12px}} .scroll {{overflow:auto;max-height:32rem}}
    table {{width:100%;border-collapse:collapse;text-align:left;font-size:14px}}
    th,td {{padding:9px;vertical-align:top;border-bottom:1px solid var(--rule);overflow-wrap:normal}}
    th {{background:var(--bg);position:sticky;top:0}} details,article+article {{margin-top:12px}}
    @media(min-width:921px) {{article+article {{margin:0}}}}</style></head>
    <body><main><header><div class="brand"><strong>QuantLab</strong> Private research · Offline review</div>
    <h1>ETF study readiness</h1><p>{escape(treasury['first'])} to {escape(treasury['last'])} ·
    {panel['common_sessions']:,} of {panel['expected_sessions']:,} shared sessions · No historical score or approval</p>
    </header><section class="pair">{_route("Q1 · SPY / IEF / BIL", result['routes']['treasury'], workspace)}
    {_route("Q2 · Fixed SPY / BIL", result['routes']['fixed_spy_bil'], workspace)}</section>
    <section><h2>What to check first</h2>{queue}
    <p>Open each study above for every qualification finding. Priority reflects evidence needs and exposure.</p></section>
    <section><h2>Split coverage through {escape(treasury['cutoff'])}</h2>
    <p>Gaps count sessions without verified terms. The combined view includes supplemental evidence
    from {len(splits['sources'])} total records. Treasury qualification uses the primary record alone.</p>
    {coverage}</section>
    <section><h2>Cash distributions</h2>{cash}</section>
    <section><h2>Closing prices</h2><p>{escape(result['quotes']['assumption'])}.
    Interim prices can affect drawdown. The high-to-low ratio uses the lower quote as denominator.
    The fixed allocation policy uses the reference close.</p>
    <details><summary>Review {len(quotes)} price differences</summary>{prices}</details></section>
    <footer><strong>Synthetic test only</strong> · {rehearsal['paired_paths']} shared price paths tested at
    {escape(rehearsal['primary_fee_bp'])} and {escape(rehearsal['sensitivity_fee_bp'])} bp.
    The simulated outcomes use invented prices.
    <p>Snapshot · <code>{escape(result['provenance']['snapshot'])}</code></p>
    <p>Review JSON SHA-256 · <code>{digest(json_bytes(result))}</code></p></footer></main></body></html>"""
