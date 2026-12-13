"""An offline HTML index. Render selected fields only, without a hidden payload."""

from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from pathlib import Path

from quantlab.contracts import Portfolio, Stage

LABELS = {Portfolio.TREND: "Trend v1", Portfolio.BUY_HOLD_SPY: "SPY", Portfolio.BUY_HOLD_80_20: "80/20 mix"}
SCREENS = {"archive": "Archive", "inconclusive": "Inconclusive", "invalid": "Invalid",
           "extend_paper": "Extend paper"}


def _card(receipt, view, linked, repeats):
    owner = view.get("ownerDecision")
    frozen = receipt["stage"] == Stage.FROZEN_HISTORICAL
    stage = "Frozen historical" if frozen else "Development"
    status = "Replayed" if view["replay"] else "Pending replay"
    decision = owner["owner_disposition"].capitalize() if owner else "None recorded"
    if owner:
        status = {"Stop": "Archived", "Finish": "Reviewed", "Fix": "Fix requested"}[decision]
    info = view["diagnostics"]
    screen = SCREENS[info["screen"]] if info else "Unavailable"
    reasons = ". ".join(escape(reason) for reason in info["reasons"]) if info else ""
    evidence = [
        ("Run", view["run"]), ("Recorded", view["recorded"]), ("Commit", view["commit"]),
        ("Freeze" if frozen else "Registration", receipt.get("freeze" if frozen else "registration", "Unavailable")),
        ("Provider", view.get("provider", "Unavailable")), ("Snapshot SHA-256", receipt["snapshot_sha256"]),
        ("Report SHA-256", receipt["artifacts"]["report.md"]),
        ("Latest matching replay", view["replay"] or "None recorded"),
    ]
    if owner:
        evidence.extend([("Decision replay", owner["replay_run_id"]), ("Decision time", owner["recorded_at_utc"])])
    audit = "".join(f"<dt>{label}</dt><dd>{escape(value)}</dd>" for label, value in evidence)
    rows = "".join(
        f'<tr><th scope="row">{LABELS[row["portfolio"]]}</th>'
        f'<td>{Decimal(row["cagr"]):.2%}</td><td>{Decimal(row["max_drawdown"]):.2%}</td></tr>'
        for row in view["metrics"]["portfolios"]
    )
    link = f'<a href="{escape(view["run"])}.html">Open dashboard →</a>' if linked else ""
    repetition = ""
    if repeats > 1:
        repetition = f" · Same snapshot as {repeats - 1} other run" + ("s" if repeats > 2 else "")
    return f"""<article data-stage="{receipt['stage']}">
      <div class="title"><h2>{escape(receipt['family'])} · {stage}</h2><span class="tag">{status}</span></div>
      <p class="dates">{escape(view['dates'][0])} – {escape(view['dates'][-1])}</p>
      <p class="dates">Run {escape(view['run'][:8])} · Revision {escape(view['commit'][:7])}{repetition}</p>
      <div class="outcome">
        <div><p><b>{'Frozen' if frozen else 'Exploratory'} screen</b> · {screen}</p>
        <p>{reasons}</p><p><b>Owner decision</b> · {decision}</p></div>
        <table aria-label="{stage} performance"><thead><tr><th scope="col">Portfolio</th>
        <th scope="col">CAGR</th><th scope="col">Max drawdown</th></tr></thead><tbody>{rows}</tbody></table>
      </div>
      {link}
      <details><summary>Evidence and run command</summary>
        <dl>{audit}</dl><p>Open the full dashboard from the checkout with the same private QL_HOME.</p>
        <code>uv run --locked --offline python -m quantlab dashboard --run {escape(view['run'])}</code>
      </details>
    </article>"""


def catalog(counts, receipts, views, *, linked=False):
    styles = Path(__file__).with_name("catalog.css").read_text()
    uses = Counter(r["snapshot_sha256"] for r in receipts)
    cards = "".join(_card(receipt, view, linked, uses[receipt["snapshot_sha256"]]) for receipt, view in views)
    if not cards:
        cards = "<p>No eligible market results in this archive.</p>"
    pending = ""
    if counts["pending"]:
        pending = f'<p class="pending">Frozen results awaiting replay · {counts["pending"]}. Outcomes withheld.</p>'
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>QuantLab · Research registry</title><style>{styles}</style></head>
<body><main>
<header><p>QuantLab · Private archive · {generated}</p>
<h1>Research registry</h1>
<p>Development attempts · {counts['develop']} &nbsp; Frozen attempts · {counts['evaluate']}</p>
<p>Displayed runs · {len(receipts)} &nbsp; Distinct input snapshots · {len(uses)}</p>
<p>Attempt counts include failed and unfinished attempts. Replays and stress tests add no independent evidence.</p>
{pending}</header>
{cards}
<footer>Each result covers its own scoring window. Maximum drawdown is the loss from peak wealth.
This offline snapshot grants no permission to begin or resume paper observation.</footer>
</main></body></html>"""
