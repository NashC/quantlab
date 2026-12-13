"""Offline market health, standalone or alongside a completed development run."""
import argparse
import fcntl
import os
import re
import tempfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from html import escape
from pathlib import Path

import warehouse as w
import alerts
import daily_quality

b, c = w.b, w.c


def read(path):
    try:
        value = c.read(path)
        if not isinstance(value, dict):
            return {}
        job = value.get("research")
        if (isinstance(job, dict) and ("references" in job or b.reference_release() is not None)
                and not alerts.reference_matches(job)):
            job["references"] = {"ok": False}
        return value
    except (OSError, ValueError):
        return {}


def fresh(record, now, minutes):
    try:
        return alerts.age(now, record["checked"]) <= timedelta(minutes=minutes)
    except (TypeError, KeyError, ValueError):
        return False


def local(stamp):
    try:
        value = datetime.fromisoformat(stamp)
        if value.tzinfo is not None:
            return value.astimezone(c.NY).strftime("%b %d %Y, %H:%M %Z")
    except (TypeError, ValueError, OverflowError):
        pass
    return "Unavailable"


ENDPOINTS = {"eod": "Bars", "div": "Dividends", "splits": "Splits"}


def coverage_row(symbol, sources, session, state, reviews):
    """Report only endpoints observed in the selected daily receipt."""
    planned = [kind for ticker, kind in w.universe.PLAN if ticker == symbol]
    if not isinstance(sources, dict):
        sources = {}
    present = [kind for kind in planned if isinstance(sources.get(kind), dict)]
    scope = " + ".join(ENDPOINTS[k].lower() for k in present).capitalize() or "Unavailable"
    if present == ["eod"] and len(planned) == 1:
        scope = "Bars only"
    elif present and present != planned:
        scope += " · incomplete"
    latest = sources["eod"].get("through") if "eod" in present else None
    latest = latest or "Unavailable"
    changes = flags = "Unavailable"
    if not session:
        # Before the first capture, a plan cannot establish actual coverage.
        return symbol, state, latest, scope, changes, flags

    def valid(item):
        return (item.get("comparison") in ("baseline", "compared", "insufficient_overlap")
                and type(item.get("flagged")) is bool and type(item.get("revisions")) is int
                and item["revisions"] >= 0 and item.get("through"))

    if present != planned or not all(valid(sources[k]) for k in present):
        return symbol, "Unavailable" if state == "Current" else state, latest, scope, changes, flags

    comparisons = {sources[k]["comparison"] for k in present}
    count = sum(sources[k]["revisions"] for k in present)
    observed = [k for k in present if sources[k]["flagged"]]
    flags = ", ".join(ENDPOINTS[k] for k in observed) or "None"
    changes = "Baseline" if comparisons == {"baseline"} else str(count)
    if "insufficient_overlap" in comparisons:
        changes = f"{count} · limited overlap"
    if state == "Current":
        # A matched snapshot must agree on the specific endpoints under review.
        # Never transfer a flag to a different symbol or to an earlier vintage.
        reported = [k for k in planned if f"{symbol}-{k}.json" in reviews]
        if reported != observed:
            state, flags = "Unavailable", "Conflicting flags"
        elif any(sources[k]["through"] != session for k in present):
            state = "Stale"
        elif count or observed or "insufficient_overlap" in comparisons:
            state = "Review"
    return symbol, state, latest, scope, changes, flags


def capture_state(daily, completed, job, batch, now):
    """Separate a missed capture at export from a later deadline the export cannot assess."""
    try:
        exported = datetime.fromisoformat(job["export_at"])
        checked = datetime.fromisoformat(job["checked"])
        if exported > checked:
            raise ValueError
        if completed:
            capture = datetime.fromisoformat(batch["completed"])
            if capture.tzinfo is None or str(capture.astimezone(c.NY).date()) != max(completed) or capture > checked:
                raise ValueError
        at_export = daily_quality.evaluate(daily, completed, exported)
        if any(daily.get(key) != value for key, value in at_export.items()):
            raise ValueError
        refreshed = daily_quality.evaluate(daily, completed, now)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "Unavailable", "Daily receipt dates, backup times or calendar checks disagree."

    if now - exported > timedelta(minutes=100):
        return "Stale", "The most recent export is over 100 minutes old."
    if refreshed["missed"] != daily["missed"]:
        return "Stale", (f'The {refreshed["expected"]} session is now due. '
                         'A later export is needed to check collection.')
    if daily["status"] in alerts.DAILY_FAILURES or daily["status"] == "WAITING":
        return daily["status"].title(), None
    return "Current", None


def daily_coverage(manifest, job, daily_status, backup, now):
    # Never mix a weekly pair with the daily universe or project a newer
    # backup's revision flags onto the local warehouse's older capture.
    batches = manifest["batches"] if manifest else {}
    captures = {k.split("/")[1]: value for k, value in batches.items() if k.startswith("days/")}
    session = max(captures, default=None)
    batch = captures.get(session, {})
    reason = None
    daily = job.get("daily", {})
    expected, latest = daily.get("expected"), daily.get("latest")
    captured = local(batch.get("completed"))
    checked = local(job.get("checked"))
    exported = local(job.get("export_at"))
    if not manifest or backup in {"Unavailable", "Pending"}:
        state = "Unavailable"
    elif backup != "Verified":
        state = backup
    elif daily_status == "UNKNOWN" or "expected" not in daily or "latest" not in daily:
        state = "Unavailable"
    elif job.get("snapshot") != manifest["snapshot"] or session != latest:
        state = "Stale"
    else:
        state, reason = capture_state(daily, set(captures), job, batch, now)

    sources = batch.get("coverage")
    if not isinstance(sources, dict):
        sources = {}
    reviews = daily["review"].get(session, []) if state == "Current" else []
    rows = [coverage_row(symbol, sources.get(symbol) or {}, session, state, reviews)
            for symbol in w.universe.SYMBOLS]
    states = {row[1] for row in rows}
    severity = ("Attention" if states - {"Waiting", "Current", "Review"}
                else "Review" if "Review" in states else "Clear")
    expected = expected or ("None due" if "expected" in daily else "Unavailable")
    notice = f'<p class="mh-Attention">{escape(reason)}</p>' if reason else ""
    info = (("Expected at export", expected), ("Latest in backup", latest or "Unavailable"),
            ("Daily capture", captured), ("Export started", exported), ("Backup check", checked))
    metadata = "".join(f"<div><dt>{label}</dt><dd>{escape(value)}</dd></div>" for label, value in info)
    content = table(["ETF", "Status", "Latest bar", "Endpoints", "Changed fields", "Review flags"],
                    rows, "Daily ETF coverage")
    return severity, f"""<div id="mh-daily"><h3>Daily ETF coverage</h3>
    <p>EODHD · Secondary feed. Each daily capture covers the whole set. Expected sessions
    and gaps refer to the backup export. Rows show the latest local daily capture.</p>
    <dl>{metadata}</dl>{notice}{content}
    <p>Changes count revised fields since the prior complete capture. Baseline means no earlier
    capture. Flags also cover limited overlap, a split or an empty dividend response.
    Bars only means dividends and splits were not requested.</p></div>"""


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
    daily_status = daily["status"] if ready and "daily_quality" not in alerts.daily_issues(daily, {}) else "UNKNOWN"
    wq = weekly.get("status") if ready and alerts.quality_issue(job) != "quality" else None
    weekly_status = wq if wq in {"CLEAR", "REVIEW", "INVESTIGATE"} else "UNKNOWN"
    daily_note = ("No session due at check" if daily_status == "WAITING"
                  else f'Latest verified · {daily.get("latest") or "—"}')
    coverage_status, coverage = daily_coverage(manifest, job, daily_status, cards[0][1], now)
    cards.append(("Daily at export", "Unavailable" if daily_status == "UNKNOWN" else daily_status.title(), daily_note))
    if ready and (job.get("overdue") or job.get("through", "") < str(alerts.expected_week(
            datetime.fromisoformat(job["checked"])))):
        weekly_status = "OVERDUE"
    cards.append(("Weekly comparison", weekly_status.title(), f'Through {weekly.get("through") or "—"}'))
    cards.append(("Alert monitor", "Checked" if alert == "OK" else "Attention",
                  "Routine reviews stay open" if alert == "OK" else alert))
    synced = bool(ready and manifest and job.get("snapshot") == manifest["snapshot"])
    n = len(manifest["batches"]) if manifest else 0
    cards.append(("Parquet", "Current" if synced else "Unavailable" if not manifest or not ready else "Behind",
                  f'{n} verified capture{"s" if n != 1 else ""}' if manifest else "Refresh the local store"))
    notes = []
    if ready and weekly.get("uncovered_sessions"):
        notes.append(f'{weekly["uncovered_sessions"]} recent sessions lack a primary comparison.')
    if daily.get("ok") is True:
        for key in ("missed", "incomplete", "failed"):
            for day in sorted(daily.get(key, []), reverse=True):
                notes.append(f'Daily {key} · {day}')
        for day, flags in sorted(daily.get("review", {}).items(), reverse=True):
            names = ", ".join(name.removesuffix(".json") for name in flags)
            notes.append(f'Daily review · {day} · {names}')
    active = manifest and any(x["status"] != "within threshold" for x in manifest["investigation"]["events"])
    review = notes or active or warning or any(x[1] == "Review" for x in cards)
    verdict = "Review" if review or coverage_status == "Review" else "Clear"
    if manifest:
        pairs = manifest["investigation"]["comparison"]
        if any(not row["sessions"] or row["split"] or row["closes"] or row["return_gaps"]
               or row["changed"] or row["screens"] for row in pairs.values()):
            verdict = "Attention"
        if any(x["status"] == "missing event" for x in manifest["investigation"]["events"]):
            verdict = "Attention"
    if coverage_status == "Attention" or any(
            x[1] not in {"Verified", "Waiting", "Review", "Clear", "Checked", "Current"} for x in cards):
        verdict = "Attention"
    return verdict, cards, notes, coverage


def fmt(value):
    return f"{D(value):,f}" if value is not None else "Missing"


def table(headers, rows, label):
    cells = "".join("<th scope=col>" + escape(h) + "</th>" for h in headers)

    def cell(header, value):
        style = f' class="mh-{escape(value)}"' if header == "Status" else ""
        return f"<td{style}>{escape(str(value))}</td>"

    body = "".join("<tr>" + "".join(map(cell, headers, row)) + "</tr>" for row in rows)
    return (f'<div class="mh-scroll" role="region" aria-label="{escape(label)}" tabindex="0">'
            f'<table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table></div>')


def evidence(manifest):
    report = manifest["investigation"]
    pairs = report["comparison"]

    def counts(field):
        return sum(x[field] for x in pairs.values())

    completed = local(manifest["batches"][report["latest"]].get("completed"))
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
         for symbol, item in pairs.items()], "Comparison with the original reference"))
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
                          + (["Precision"] if field == "cash" else []), rows, label))
    data.append('<p>Last seen shows the capture date. A session leaving the rolling window stays on record. '
                f'Collector snapshot <code>{escape(manifest["snapshot"][:12])}</code> · '
                f'Reference <code>{escape(manifest["reference"][:12])}</code></p>')
    return "".join(data)


def reference_panel(job, now):
    if "references" not in job:
        return "", ""
    level = alerts.reference_level(job, now)
    try:
        ref = job["references"]
        if (not ref["ok"] or not job["ok"] or ref["snapshot"] != job["snapshot"]
                or not fresh(job, now, 100)):
            raise ValueError
        names = {"curve": "Treasury curve", "bills": "Treasury bills",
                 "local_curve": "Local curve", "local_bills": "Local bills"}
        series = ref["series"]
        rows = []
        for key in ["curve", "bills", *sorted(series.keys() - {"curve", "bills"})]:
            item = series.get(key, {})
            notes = list(item.get("flags", []))
            if item.get("changed"):
                notes.append(f'{item["changed"]} changed')
            if item.get("removed"):
                notes.append(f'{item["removed"]} removed')
            if item.get("inserted"):
                notes.append(f'{item["inserted"]} inserted')
            if item.get("first_revision"):
                notes.append(f'First change {item["first_revision"]}')
            state = item.get("state", "Missing")
            if key in ("curve", "bills") and datetime.fromisoformat(ref["due"]) < b.reference_due(
                    now - timedelta(minutes=35)):
                state = "Stale"
            rows.append((names.get(key, key), state, item.get("last", "—"), item.get("rows", "—"),
                         local(item.get("observed")), " · ".join(notes) or "—", item.get("receipt", "")[:12]))
        body = (f'<p>{int(ref["captures"])} snapshots · Restored {local(job["restored"])} · '
                f'Treasury target {local(ref["due"])}. Holidays or publication delays can leave quotes '
                'behind target. Other imports show the last saved file.</p>' +
                table(("Series", "Status", "Through", "Rows", "Observed", "Checks", "Receipt"),
                      rows, "Reference data"))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        level, body = "Attention", "<p>Reference collection or restore replay unavailable.</p>"
    # The embedded research page reserves main section elements for top-level navigation.
    return level, '<div id="mh-references"><h3>Reference data</h3>' + body + '</div>'


def panel(manifest, status, now, alert, expanded=False):
    try:
        verdict, cards, notes, coverage = health(status, manifest, now, alert)
    except (KeyError, ValueError, TypeError, AttributeError):
        verdict, cards, notes, coverage = health({}, manifest, now, "Check backup status files")

    ref_level, references = reference_panel(status.get("research", {}), now)
    if ref_level == "Attention" or ref_level == "Review" and verdict == "Clear":
        verdict = ref_level

    def card_detail(value):
        return re.sub(r"\d{4}-\d{2}-\d{2}", r'<span class="mh-date">\g<0></span>', escape(str(value)))

    markup = "".join(f'<div><small>{escape(title)}</small><strong>{escape(state)}</strong>'
                     f'<small>{card_detail(detail)}</small></div>' for title, state, detail in cards)
    findings = "".join(f"<p>{escape(line)}</p>" for line in notes)
    if len(notes) > 3:
        findings = (f'<details class="mh-notes"><summary>{len(notes)} coverage notes and review flags'
                    f'</summary>{findings}</details>')
    detail = evidence(manifest) if manifest else '<p>Verified local comparison unavailable.</p>'
    return f"""<details id="market-health" {'open' if expanded else ''}>
    <summary><strong>Data health</strong><b class="mh-{verdict}">{verdict}</b>
    <span>Page generated · {local(now.isoformat())}</span></summary>
    <div class="mh-body"><div class="mh-cards">{markup}</div>
    {findings}{coverage}{references}{detail}</div></details>"""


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
        try:
            temp.write(html.encode())
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, path)
        except BaseException:
            Path(temp.name).unlink(missing_ok=True)
            raise
    return path


def select(root, research):
    # Pin the already rendered development page. Scheduled refresh never loads
    # the research package, evaluates a strategy or opens the research archive.
    render("", research)
    body = research.encode()
    digest = c.sha(body)
    w.publish(root / (digest + ".html"), body)
    save(root, "DEVELOPMENT", digest)


def pinned(root):
    selected = root / "DEVELOPMENT"
    b.require(not selected.is_symlink(), "unexpected development pointer")
    digest = selected.read_text().strip()
    b.require(re.fullmatch(w.q.HASH, digest), "invalid page digest")
    return digest, w.hashed(root / (digest + ".html"), digest).decode()


def embedded_data(html):
    matches = re.findall(r'<script type="application/json" id="data">(.+?)</script>', html, re.S)
    b.require(len(matches) == 1, "expected one research payload")
    return matches[0]


def update(root, manifest, status, now, alert, *, replacement=None, expect_pin=None):
    # Serialize manual page upgrades with scheduled refreshes. The hourly
    # job always reads the pointer under this lock and never opens an archive.
    root.mkdir(exist_ok=True, mode=0o700)
    b.require(not root.is_symlink() and not root.stat().st_mode & 0o077, "private folder required")
    with (root / "pages.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if replacement is not None:
            b.require(manifest is not None, "cannot change the pin without a verified warehouse")
            render("", replacement)
        if expect_pin is not None:
            digest, original = pinned(root)
            b.require(digest == expect_pin, "selected development page changed")
            b.require(replacement is not None and embedded_data(original) == embedded_data(replacement),
                      "research payload changed during dashboard upgrade")

        standalone = render(panel(manifest, status, now, alert, expanded=True))
        page = save(root, "health.html", standalone)
        selected = root / "DEVELOPMENT"
        if replacement is None and not selected.exists():
            return page
        research = replacement if replacement is not None else pinned(root)[1]
        combined = render(panel(manifest, status, now, alert), research)
        if replacement is None:
            return save(root, "dashboard.html", combined)

        # Keep the prior pointer if publication fails. A candidate HTML
        # object can safely remain in the immutable cache after rollback.
        with tempfile.TemporaryDirectory(dir=root) as staging:
            pending = save(Path(staging), "dashboard.html", combined)
            previous = Path(staging) / "DEVELOPMENT"
            if selected.exists():
                os.link(selected, previous)
            select(root, replacement)
            target = root / "dashboard.html"
            try:
                os.replace(pending, target)
            except OSError:
                # The old pointer is already on disk even if the volume filled.
                if previous.exists():
                    os.replace(previous, selected)
                else:
                    selected.unlink()
                raise
            return target


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", help="include a hashed development run using the research dashboard package")
    parser.add_argument("--expect-pin", help="require this prior digest and identical research data for a UI upgrade")
    args = parser.parse_args()
    if args.expect_pin is not None and not args.run:
        parser.error("--expect-pin requires --run")
    replacement = development(b.LAB, args.run) if args.run else None
    now = datetime.now(UTC)
    try:
        manifest = w.load()
    except (OSError, ValueError, KeyError, TypeError, b.Failure):
        manifest = None
    print(update(w.ROOT, manifest, read(b.BASE / "status.json"), now, alerts.report(now),
                 replacement=replacement, expect_pin=args.expect_pin))
    return int(manifest is None)


if __name__ == "__main__":
    raise SystemExit(main())
