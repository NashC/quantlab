"""One offline view of the Treasury snapshot, reference warehouse and dated delivery audit."""

import argparse
import os
import re
import tomllib
from datetime import UTC, date, datetime
from decimal import Decimal
from html import escape
from pathlib import Path

from quantlab import paired_actions, readiness, research_dataset, warehouse_pin
from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.dashboard import _private_page
from quantlab.dashboard.command_center import _list, _operations, delivery_checks
from quantlab.history import _blob
from quantlab.history_coverage import STARTS
from quantlab.history_sources import _json, _read
from quantlab.study_registration import FIRST, LAST, SYMBOLS


def _match_pair(manifest, inventory):
    # Staging and import have different IDs. Compare both original files by name and hash.
    sources = manifest["sources"]
    if (manifest["provider"] != "Marilux" or len(sources) != 1
            or manifest["through"] != inventory["through"]
            or sorted(sources[0]["symbols"]) != SYMBOLS):
        raise ValueError("Expected one three-fund snapshot with the same cutoff")
    zips = {k: v for k, v in sources[0]["files"].items() if k.endswith(".zip")}
    if len(zips) != 2 or zips != inventory["files"]:
        raise ValueError("Staged ZIPs differ from the imported originals")


def _check_notes(notes, inventory, bundle, files):
    # These check recorded settings and bytes only. File metadata is never a
    # substitute for a recorded browser completion time.
    names = {bundle["raw_file"], bundle["adjusted_file"]}
    if (notes["inventory"] != inventory or len(names) != 2 or names != set(notes["delivery"])
            or notes["source_page"] != bundle["source_url"]
            or notes["observed_settings"] != bundle["settings"]
            or f'{notes["terms"]} reviewed {notes["terms_reviewed_on"]}' != bundle["terms_reference"]):
        raise ValueError("Capture notes differ from the imported bundle")
    for name in names:
        item = notes["delivery"][name]
        if (item["marilux_origin_checked"] is not True or item["sha256"] != digest(files[name])
                or type(item["bytes"]) is not int or item["bytes"] != len(files[name])):
            raise ValueError("Capture record does not match the original ZIP")


def _check_receipts(delivery, observed):
    """Reconcile the supplied summaries with receipts. This does not authenticate the export."""
    previous_week = last = None
    for row in delivery["weekly"]:
        week = date.fromisoformat(row["vintage"])
        stamp = datetime.fromisoformat(row["completed"])
        if (week.isoformat() != row["vintage"] or previous_week and week <= previous_week
                or stamp.tzinfo is None or stamp > observed or last is not None and stamp <= last
                or not re.fullmatch(r"[0-9a-f]{64}", row.get("receipt", ""))):
            raise ValueError("Invalid weekly receipt identity, order or completion time")
        previous_week, last = week, stamp

    _check_flags(delivery["daily"], delivery["status"])
    _check_flags(delivery["supplements"], delivery["status"].get("actions", {}))
    _check_schedule(delivery, observed)


def _check_flags(rows, summary):
    reviews = {}
    for row in rows:
        flags = row.get("flags")
        if (not isinstance(flags, list) or not all(isinstance(f, str) and f for f in flags)
                or len(flags) != len(set(flags))):
            raise ValueError("Missing or invalid receipt flags")
        if flags:
            reviews[row["vintage"]] = flags
    if reviews != summary.get("review", {}):
        raise ValueError("Review flags differ from receipt history")


def _check_schedule(delivery, observed):
    status = delivery["status"]
    state = delivery["commissioning"]
    # Match collector/backup/daily_quality.py at the observation time, never today's date.
    local = observed.astimezone(NEW_YORK)
    start, today = date.fromisoformat(status["start"]), local.date()
    calendar = xnys(start, today)
    sessions = {d.date().isoformat() for d in calendar.sessions_in_range(start, today)}
    due = sessions.copy()
    if (local.hour, local.minute) < (18, 35):
        due.discard(today.isoformat())
    complete = {r["vintage"] for r in delivery["daily"]}
    failures = set(status["failed"]) | set(status["incomplete"])
    if (status["expected"] != max(due, default=None) or complete & failures or not failures <= sessions
            or len(failures) != len(status["failed"]) + len(status["incomplete"])
            or status["missed"] != sorted(due - complete - failures)):
        raise ValueError("Daily summary differs from scheduled receipts")
    current = max(due | complete | failures, default=None)
    expected = next((k.upper() for k in ("failed", "incomplete", "missed", "review")
                     if current in status[k]), "CLEAR" if current else "WAITING")
    if status["status"] != expected:
        raise ValueError("Daily status differs from receipt history")

    if "actions" in status:
        actions = status["actions"]
        active = {d for d in complete if d >= actions["start"]}
        due = {d for d in active if d < today.isoformat() or (local.hour, local.minute) >= (18, 50)}
        done, failed = set(actions["completed"]), set(actions["failed"])
        if (done & failed or not (done | failed) <= active
                or actions["missed"] != sorted(due - done - failed)):
            raise ValueError("Supplement summary differs from scheduled receipts")

    waiting = []
    if (not complete and delivery["first_scheduled_session"] not in failures
            and delivery["first_scheduled_session"] not in status["missed"]):
        waiting.append("first_scheduled_delivery")
    if len(complete) < 2:
        waiting.append("revision_comparison")
    if state["pending_action_dates"]:
        waiting.append("rotating_actions")
    if state["waiting_for"] != waiting:
        raise ValueError("Waiting list differs from receipt history")


def _check_delivery(delivery):
    observed, live, _ = delivery_checks(delivery)
    if observed > datetime.now(UTC):
        raise ValueError("Delivery observation is in the future")
    if not all(re.fullmatch(r"[0-9a-f]{64}", delivery.get(field, ""))
               for field in ("manifest", "snapshot", "export_sha256", "comparison_sha256")):
        raise ValueError("Supply a complete delivery report with recovery fingerprints")
    if "launch_sessions" not in delivery or delivery["status"].get("ok") is not True:
        raise ValueError("Supply the complete launch and recovery check")
    status = delivery["status"]
    state = delivery["commissioning"]
    if (state["primary_review_dates"] != sorted(status["review"])
            or state["action_review_dates"] != sorted(status.get("actions", {}).get("review", {}))):
        raise ValueError("Delivery summary omits or changes review dates")
    _check_receipts(delivery, observed)
    if "continuity" in delivery:
        prior = delivery["continuity"]
        before = datetime.fromisoformat(prior["previous_as_of"])
        if (not live or before.tzinfo is None or before >= observed
                or not re.fullmatch(r"[0-9a-f]{64}", prior["previous_sha256"])):
            raise ValueError("Invalid earlier Pi observation")
        for kind in ("weekly", "daily", "supplements"):
            kept = prior["retained"][kind]
            expected = sum(datetime.fromisoformat(r["completed"]) <= before for r in delivery[kind])
            if type(kept) is not int or kept != expected:
                raise ValueError("Inconsistent receipt continuity")


def collect(home, warehouse, market_python, snapshot, events, operations,
            paired_inventory=None, dividend_inventory=None, capture_notes=None):
    if (paired_inventory is None) != (dividend_inventory is None):
        raise ValueError("Supply both price and dividend inventory IDs")
    if capture_notes is not None and paired_inventory is None:
        raise ValueError("Capture notes require the paired inventory")
    actions = notes_hash = None
    if paired_inventory is not None:
        history = home / "history"
        manifest = _json(_blob(history / "snapshots", snapshot))
        inventory = _json(_blob(history / "inventories", paired_inventory))
        _match_pair(manifest, inventory)
        if capture_notes is not None:
            data = _read(capture_notes)
            notes_hash = digest(data)
            objects = history / "objects"
            bundle = _blob(objects, manifest["sources"][0]["files"]["bundle.toml"])
            _check_notes(_json(data), paired_inventory, tomllib.loads(bundle.decode()),
                         {k: _blob(objects, v) for k, v in inventory["files"].items()})
        actions = paired_actions.investigate(home, paired_inventory, dividend_inventory, events)
    screen, record = warehouse_pin.screen_and_pin(
        home, warehouse, market_python, SYMBOLS, FIRST, LAST, "buy_and_hold")
    references = warehouse_pin.reference_ids(record["pin"]["selection"], SYMBOLS)
    review, _, _ = research_dataset.assemble(
        home, events, snapshot=snapshot, references=references, symbols=SYMBOLS,
        start=FIRST, through=LAST, profile="buy_and_hold", warehouse=record)
    study = readiness.assess_treasury(home, snapshot=snapshot, events=events)
    if (study["pins"]["evidence"] != review["evidence"]["evidence.json"]
            or study["expected_returns"] + 1 != review["sessions"]
            or actions and actions["issuer_sha256"] != study["pins"]["evidence"]):
        raise ValueError("Study and reference checks used different evidence or dates")
    payload = _read(operations)
    delivery = _json(payload)
    _check_delivery(delivery)
    research_dataset.check_current(home, review)
    return render(screen, review, study, delivery, digest(payload), actions, notes_hash)


def _details(label, messages):
    return f"<details><summary>{escape(label)}</summary>{_list(messages)}</details>"


def _adjustment_rows(data):
    rows = []
    for day, item in data["cash_findings"].items():
        amount = item["staged"]
        label = "Dividend absent from the separate CSV" if amount is None else f"CSV ${amount}"
        if item["supports_omitted_adjustment"]:
            result = "Prices support an omitted adjustment"
        elif item["issuer_compatible"] is None:
            result = "Adjustment comparison inconclusive"
        elif item["issuer_compatible"] is False:
            result = "Issuer amount outside the implied range"
        elif item["staged_compatible"]:
            result = "Both amounts fit the implied range"
        else:
            result = "Issuer amount fits the implied range"
        rows.append(f'{day} · {label} · Issuer ${item["issuer"]} · {result}')
    rows.extend(f'{day} · Issuer amount outside the implied range'
                for day in data["issuer_cash_excluded"] if day not in data["cash_findings"])
    rows.extend(f'{r["first"]} to {r["last"]} · Inconsistent adjustment factors'
                for r in data["inconsistent_blocks"])
    outside = data["reconstruction"]["staged_omitting_absent"]["outside"]
    if outside:
        rows.append(f"{outside} adjusted closes outside the staged cash model")
    return rows


def _comparison(symbol, review, study, actions):
    item = study["funds"][symbol]
    raw = review["sensitivity"][symbol]["raw"]
    if raw is None:
        comparison = "Comparison unavailable"
        worst = "Resolve missing or invalid inputs"
    else:
        count = raw["different"]
        noun = "difference" if count == 1 else "differences"
        comparison = f'{count:,} {noun} in {raw["compared"]:,} shared closes'
        gap = raw["worst"]
        worst = (f'Largest gap · {Decimal(gap["gap_bp"]):+.4f} bp on {gap["date"]}' if raw["different"]
                 else "Shared closes agree")
        if raw["compared"] != review["sessions"] or raw.get("candidate_only") or raw.get("reference_only"):
            worst += " · Partial comparison"
    unavailable = sum(g["sessions"] for g in item["gaps"])
    receipt = "Present" if review["funds"][symbol]["retrieval"] else "Unconfirmed"
    facts = [f'{unavailable:,} missing price sessions', f'Download receipt · {receipt}',
             f'{item["uncovered_sessions"]["splits"]:,} sessions without split coverage in this issuer file',
             f'Volume · {item["volume"]}']
    findings = item["issues"] + [f"{day} · {reason}" for day, reason in item["flags"]]
    diagnostics = ""
    if actions is not None:
        data = actions["funds"][symbol]
        rows = _adjustment_rows(data)
        diagnostics = _details(f'Adjustment findings ({len(rows)})', rows)
    return f"""<article><small>{escape(item["status"])}</small><h3>{escape(symbol)}</h3>
      <b>{escape(comparison)}</b><p>{escape(worst)}</p>{_list(facts)}
      {_details("Evidence and next steps", findings + item["actions"])}{diagnostics}</article>"""


def _warehouse(screen):
    rows = []
    funds = screen["funds"]
    for ticker, item in sorted(funds.items(), key=lambda pair: (pair[0].removesuffix(".US") not in STARTS, pair[0])):
        missing = sum(g["sessions"] for g in item["gap_ranges"])
        state = {"BLOCKED": "Review", "REFERENCE_CANDIDATE": "Candidate"}[item["status"]]
        cells = [ticker, item["first"], item["through"], f'{item["bars"]:,}', f"{missing:,}",
                 str(len(item["flags"]))]
        note = _details(state, item["blockers"] + item["warnings"] + [item["snapshot"]])
        rows.append("<tr>" + "".join(f"<td>{escape(x)}</td>" for x in cells) + f"<td>{note}</td></tr>")
    return f"""<div class="scroll" role="region" aria-label="ETF histories" tabindex="0">
    <table><thead><tr><th>ETF</th><th>First</th><th>Last</th><th>Bars</th><th>Missing</th>
    <th>Flags</th><th>Reference review</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"""


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f5f3;color:#163134;font:16px/1.5 system-ui,sans-serif}
main{max-width:1160px;margin:auto;padding:clamp(12px,3vw,38px);overflow-wrap:anywhere}
header{background:#103338;color:#fff;padding:clamp(20px,4vw,50px);border-radius:18px}
h1,h2,h3,p{margin:6px 0 12px}h1{font-size:clamp(30px,5vw,50px);line-height:1.08;letter-spacing:-.04em}
h2{margin-top:28px}h3{font-size:26px}article p{font-variant-numeric:tabular-nums}header b{color:#ffdf93}.grid+section{margin-top:14px}header small{color:#92ded0}
small{letter-spacing:.09em;text-transform:uppercase;font-weight:700;color:#80501a}
section,article{background:white;border:1px solid #ccd9d6;padding:20px;border-radius:14px;min-width:0}
.grid,.checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,275px),1fr));gap:14px}
.checks{grid-template-columns:repeat(auto-fit,minmax(min(100%,170px),1fr))}
.checks div{background:#edf5f3;padding:12px;border-radius:8px}.checks b{display:block}
ul{padding-left:20px}li{margin:5px 0}summary{color:#00635e;cursor:pointer;font-weight:650;padding:10px 0}
:focus-visible{outline:3px solid #128580;outline-offset:2px}
.scroll{overflow:auto;max-height:29rem}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid #d9e3df;padding:8px 12px;text-align:left;white-space:nowrap}
th{position:sticky;top:0;background:#e1eeea}td details{min-width:145px;max-width:300px;white-space:normal}
footer{margin-top:22px;color:#465e60;font-size:14px}p,li{font-size:15px}
"""


def render(screen, review, study, delivery, fingerprint, actions=None, notes_hash=None):
    funds = screen["funds"]
    candidates = sum(r["status"] == "REFERENCE_CANDIDATE" for r in funds.values())
    missing = sum(g["sessions"] for r in funds.values() for g in r["gap_ranges"])
    cards = "".join(_comparison(s, review, study, actions) for s in SYMBOLS)
    pins = [f'{label} · {key}' for label, key in study["pins"].items()]
    pins += [f'Warehouse pin · {review["inputs"]["warehouse"]["pin_sha256"]}',
             f'Cross-provider review · {digest(json_bytes(review))}', f'Delivery report · {fingerprint}']
    if notes_hash:
        pins.append(f"Capture notes · {notes_hash}")
    for field in ("manifest", "snapshot", "export_sha256", "comparison_sha256"):
        if field in delivery:
            pins.append(f'Delivery {field} · {delivery[field]}')
    capture = ("Original ZIPs and settings match the capture notes. Transfer times are checked separately."
               if notes_hash else "Capture notes were not compared.")
    launch = [f'{row["session"]} · Primary {row["primary"]} · Supplement {row["supplement"]}'
              for row in delivery.get("launch_sessions", [])]
    observation = ("The Pi export matched the restored archive at the time shown."
                   if delivery["pi_export_matched"] else "Local restore only. The Pi export remains unverified.")
    note = "No staged dividend comparison selected."
    if actions is not None:
        note = ("Adjustment checks assume the documented BIL reverse split and no other splits. "
                "A missing cash row remains unverified.")
        pins += [f'Price inventory · {actions["paired_inventory"]}',
                 f'Dividend inventory · {actions["dividend_inventory"]}']
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>QuantLab · Research operations</title><style>{_STYLE}</style></head><body><main>
    <header><small>QuantLab &nbsp; / &nbsp; Research operations</small><h1>Treasury study</h1>
    <p>{FIRST} → {LAST} &nbsp; · &nbsp; {review["sessions"]:,} expected closes per ETF</p>
    <b>Snapshot qualification · {escape(study["checks"]["qualification"])}</b>
    <p>{escape(study["action"])}</p>Private diagnostic only. No study execution or approval.</header>
    <h2>Price and action evidence</h2>
    <p>Raw Marilux closes compared with EODHD. Signed gaps use EODHD as the denominator.
    One basis point (bp) equals 0.01%. {note}</p><p>{capture}</p><div class="grid">{cards}</div>
    <section><b>Cross-provider check · {escape(review["status"])}</b>
    {_details("Study findings", study["issues"])}
    {_details("Cross-provider findings", review["blockers"] + review["warnings"])}</section>
    <h2>Collection and recovery</h2><section>{_operations(delivery)}
    <p>{observation}</p>{_list(launch)}</section>
    <h2>ETF warehouse</h2><section><b>{len(funds)} histories · {candidates} reference candidates ·
    {missing:,} missing fund sessions</b><p>Full selected histories may extend beyond the study.
    Expand a review for the source ID and any outstanding checks.</p>{_warehouse(screen)}</section>
    <footer>{_details("Input fingerprints", pins)}</footer></main></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    for name in ("warehouse", "market-python", "events", "operations", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--capture-notes", type=Path)
    parser.add_argument("--paired-inventory")
    parser.add_argument("--dividend-inventory")
    args = vars(parser.parse_args())
    out = args.pop("out").expanduser()
    parent = out.parent.resolve(strict=True)
    if (out.suffix.lower() != ".html" or parent.is_relative_to(args["home"].resolve())
            or any((folder / ".git").exists() for folder in (parent, *parent.parents))):
        parser.error("Choose a new private .html file outside Git and the archive")
    _private_page(parent / out.name, collect(**args))
