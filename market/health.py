"""Offline market health, standalone or alongside a completed development run."""
import argparse
import os
import re
import tempfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from html import escape

import warehouse as w
import alerts

b, c = w.b, w.c


def read(path):
    try:
        value = c.read(path)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def fresh(record, now, minutes):
    try:
        return alerts.age(now, record["checked"]) <= timedelta(minutes=minutes)
    except (TypeError, KeyError, ValueError):
        return False


def local(stamp):
    return datetime.fromisoformat(stamp).astimezone(c.NY).strftime("%b %d %Y, %H:%M %Z")


def health(status, manifest, now, alert):
    cards = []
    warning = False
    for key, title in (("collector", "Pi archive"), ("research", "Research archive")):
        job = status.get(key, {})
        warning |= bool(job.get("warning"))
        if job.get("pending"):
            result = "Pending"
        elif job.get("ok") is not True:
            result = "Failed" if job.get("ok") is False else "Unavailable"
        elif not fresh(job, now, 100):
            result = "Stale"
        else:
            result = "Verified"
        detail = local(job["checked"]) if result == "Verified" else "Check backup status"
        cards.append((title, result, job.get("warning") or detail))
    job = status.get("collector", {})
    daily, weekly = job.get("daily", {}), job.get("quality", {})
    ready = cards[0][1] == "Verified"
    dq = daily.get("status") if ready and daily.get("ok") is True else None
    wq = weekly.get("status") if ready and alerts.quality_issue(job) != "quality" else None
    daily_status = dq if dq in {"CLEAR", "WAITING", "FAILED", "INCOMPLETE", "MISSED", "REVIEW"} else "UNKNOWN"
    weekly_status = wq if wq in {"CLEAR", "REVIEW", "INVESTIGATE"} else "UNKNOWN"
    daily_note = "No session due at check" if dq == "WAITING" else f'Latest verified · {daily.get("latest") or "—"}'
    cards.append(("Daily ETFs", daily_status.title(), daily_note))
    if ready and (job.get("overdue") or job.get("through", "") < str(alerts.expected_week(
            datetime.fromisoformat(job["checked"])))):
        weekly_status = "OVERDUE"
    cards.append(("Weekly comparison", weekly_status.title(), f'Through {weekly.get("through") or "—"}'))
    cards.append(("Alert monitor", "Checked" if alert == "OK" else "Attention",
                  "Routine reviews stay open" if alert == "OK" else alert))
    synced = bool(ready and manifest and job.get("snapshot") == manifest["snapshot"])
    n = len(manifest["batches"]) if manifest else 0
    cards.append(("Parquet", "Current" if synced else "Unavailable" if not manifest else "Behind",
                  f'{n} verified capture{"s" if n != 1 else ""}' if manifest else "Refresh the local store"))
    notes = []
    if ready and weekly.get("uncovered_sessions"):
        notes.append(f'{weekly["uncovered_sessions"]} recent sessions lack a primary comparison.')
    if ready and daily.get("ok"):
        for key in ("missed", "incomplete", "failed", "review"):
            dates = sorted(daily.get(key, []))
            if dates:
                notes.append(f'Daily {key} · {len(dates)} dates, most recent {dates[-1]}.')
    active = manifest and any(x["status"] != "within threshold" for x in manifest["investigation"]["events"])
    verdict = "Review" if notes or active or warning or any(x[1] == "Review" for x in cards) else "Clear"
    if manifest:
        pairs = manifest["investigation"]["comparison"]
        if any(not row["sessions"] or row["split"] or row["closes"] or row["return_gaps"]
               or row["changed"] or row["screens"] for row in pairs.values()):
            verdict = "Attention"
        if any(x["status"] == "missing event" for x in manifest["investigation"]["events"]):
            verdict = "Attention"
    if any(x[1] not in {"Verified", "Waiting", "Review", "Clear", "Checked", "Current"} for x in cards):
        verdict = "Attention"
    return verdict, cards, notes


def fmt(value):
    return f"{D(value):,f}" if value is not None else "Missing"


def table(headers, rows):
    cells = "".join("<th scope=col>" + escape(h) + "</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
    return f'<div class="mh-scroll"><table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table></div>'


def evidence(manifest):
    report = manifest["investigation"]
    pairs = report["comparison"]

    def counts(field):
        return sum(x[field] for x in pairs.values())

    completed = local(manifest["batches"][report["latest"]]["completed"])
    scope = "Daily" if report["latest"].startswith("days/") else "Weekly"
    data = [f'<h3>{scope} capture · SPY and BIL · {escape(completed)}</h3>',
            '<p>Latest EODHD capture against the original 2026 reference. '
            'These checks are separate from the research run and the weekly monitor.</p>']
    if any(item["split"] for item in pairs.values()):
        data.append("<p>Split detected. Check share units before interpreting volume.</p>")
    data.append(table(["ETF", "Through", "Closes differing", "Returns > 1 bp", "Targets changed", "Liquidity changes"],
        [(symbol, item["through"] or "No overlap", *(
          f"{item[n]} / {item[d]}" if item[d] else "—" for n, d in (
          ("closes", "sessions"), ("return_gaps", "returns"), ("changed", "decisions"), ("screens", "windows"))))
         for symbol, item in pairs.items()]))
    for field, label, unit in (("volume", "Share volume", "Marilux"), ("cash", "Distributions in USD", "Issuer")):
        items = sorted((x for x in report["events"] if x["field"] == field),
                       key=lambda x: (x["status"] != "review", x["day"], x["symbol"]))
        if not items:
            continue
        data.append(f'<h3>{label}</h3>')
        if field == "volume":
            large = [x for x in items if x["status"] == "review" and not x["rounding"]]
            note = f" Whole-share rounding cannot explain {len(large)} current gaps above 1%." if large else ""
            data.append(f"<p>Review above 1%. Also tracking differences over 100 shares.{note}</p>")
        else:
            effects = [abs(D(x["cash_gap_bp"])) for x in items if x.get("cash_gap_bp") is not None
                       and x["status"] == "review"]
            effect = (f" Largest flagged difference as a share of the prior close is {max(effects):.6f} bp."
                      if effects else "")
            data.append(f'<p>{counts("precision_matches")} of {counts("cash")} compared amounts match after '
                        f'rounding the reference to five decimals. The $0.000001 tolerance still applies.{effect}</p>')
        rows = []
        for item in items:
            diff = "—" if item["gap"] is None else (f'{D(item["percent"]):+.4f}%' if field == "volume"
                                                    else f'{D(item["gap"]):+.6f}')
            status = "5-decimal match" if field == "cash" and item["rounding"] else "—"
            rows.append([item["symbol"], item["day"], fmt(item["primary"]), fmt(item["secondary"]),
                         diff, item["status"].title(), item["revisions"], item["last"].split("/")[1]]
                        + ([status] if field == "cash" else []))
        data.append(table(["ETF", "Session", unit, "EODHD", "Difference", "Status", "Revisions", "Last seen"]
                          + (["Precision"] if field == "cash" else []), rows))
    data.append('<p>Last seen shows the capture date. A session leaving the rolling window stays on record. '
                f'Collector snapshot <code>{escape(manifest["snapshot"][:12])}</code> · '
                f'Reference <code>{escape(manifest["reference"][:12])}</code></p>')
    return "".join(data)


def panel(manifest, status, now, alert, expanded=False):
    try:
        verdict, cards, notes = health(status, manifest, now, alert)
    except (KeyError, ValueError, TypeError, AttributeError):
        verdict, cards, notes = health({}, manifest, now, "Check backup status files")
    markup = "".join(f'<div><small>{escape(title)}</small><strong>{escape(state)}</strong>'
                     f'<small>{escape(str(detail))}</small></div>' for title, state, detail in cards)
    detail = evidence(manifest) if manifest else '<p>Verified local comparison unavailable.</p>'
    return f"""<details id="market-health" {'open' if expanded else ''}>
    <summary><strong>Data health</strong><b class="mh-{verdict}">{verdict}</b>
    <span>Snapshot · {local(now.isoformat())}</span></summary>
    <div class="mh-body"><div class="mh-cards">{markup}</div>
    {''.join('<p>'+escape(line)+'</p>' for line in notes)}{detail}</div></details>"""


def render(block, research=None):
    style = (w.HERE / "health.css").read_text()
    if research is None:
        return f"""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
        <title>QuantLab · Data health</title><style>{style}</style>
        <body class="mh-page"><main><h1>QuantLab</h1>{block}</main></body></html>"""
    marker = '<section id="overview">'
    if research.count(marker) != 1 or research.count("</head>") != 1:
        raise ValueError("Unexpected research dashboard template")
    return research.replace("</head>", f"<style>{style}</style></head>", 1).replace(marker, marker + block, 1)


def development(home, run):
    from quantlab import dashboard, lineage, records
    receipt = lineage._completed_receipt(records.run_path(home, run))
    if receipt["operation"] != "develop":
        raise ValueError("Choose a completed development run")
    return dashboard.render(dashboard.archived(home, run))


def save(root, filename, html):
    root.mkdir(exist_ok=True, mode=0o700)
    b.require(not root.is_symlink() and not root.stat().st_mode & 0o077, "private folder required")
    path = root / filename
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as temp:
        temp.write(html.encode())
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, path)
    return path


def select(root, research):
    # Pin the already rendered development page. Scheduled refresh never loads
    # the research package, evaluates a strategy or opens the research archive.
    render("", research)
    body = research.encode()
    digest = c.sha(body)
    w.publish(root / (digest + ".html"), body)
    save(root, "DEVELOPMENT", digest)


def update(root, manifest, status, now, alert):
    block = panel(manifest, status, now, alert, expanded=True)
    page = save(root, "health.html", render(block))
    selected = root / "DEVELOPMENT"
    if selected.exists():
        digest = selected.read_text().strip()
        b.require(re.fullmatch(w.q.HASH, digest), "invalid page digest")
        research = w.hashed(root / (digest + ".html"), digest).decode()
        block = panel(manifest, status, now, alert)
        page = save(root, "dashboard.html", render(block, research))
    return page


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", help="include a hashed development run using the research dashboard package")
    args = parser.parse_args()
    now = datetime.now(UTC)
    try:
        manifest = w.load()
    except (OSError, ValueError, KeyError, TypeError, b.Failure):
        manifest = None
    if args.run:
        select(w.ROOT, development(b.LAB, args.run))
    print(update(w.ROOT, manifest, read(b.BASE / "status.json"), now, alerts.report(now)))
    return int(manifest is None)


if __name__ == "__main__":
    raise SystemExit(main())
