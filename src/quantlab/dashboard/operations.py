"""One offline view of the Treasury snapshot, reference warehouse and dated delivery audit."""

import argparse
import os
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from pathlib import Path

from quantlab import paired_actions, readiness, research_dataset, warehouse_pin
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


def collect(home, warehouse, market_python, snapshot, events, operations,
            paired_inventory=None, dividend_inventory=None):
    if (paired_inventory is None) != (dividend_inventory is None):
        raise ValueError("Supply both price and dividend inventory IDs")
    actions = None
    if paired_inventory is not None:
        history = home / "history"
        _match_pair(_json(_blob(history / "snapshots", snapshot)),
                    _json(_blob(history / "inventories", paired_inventory)))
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
    observed, _, _ = delivery_checks(delivery)
    if observed > datetime.now(UTC):
        raise ValueError("Delivery observation is in the future")
    research_dataset.check_current(home, review)
    return render(screen, review, study, delivery, digest(payload), actions)


def _details(label, messages):
    return f"<details><summary>{escape(label)}</summary>{_list(messages)}</details>"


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
             f'{item["uncovered_sessions"]["splits"]:,} sessions without independent split coverage',
             f'Volume · {item["volume"]}']
    findings = item["issues"] + [f"{day} · {reason}" for day, reason in item["flags"]]
    diagnostics = ""
    if actions is not None:
        data = actions["funds"][symbol]
        rows = [f'{day} · Dividend absent from the separate CSV' for day in data["staged_missing"]]
        rows.extend(f'{day} · Adjustments exclude issuer cash' for day in data["issuer_cash_excluded"])
        rows.extend(f'{r["first"]} to {r["last"]} · Inconsistent adjustment factors'
                    for r in data["inconsistent_blocks"])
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


def render(screen, review, study, delivery, fingerprint, actions=None):
    funds = screen["funds"]
    candidates = sum(r["status"] == "REFERENCE_CANDIDATE" for r in funds.values())
    missing = sum(g["sessions"] for r in funds.values() for g in r["gap_ranges"])
    cards = "".join(_comparison(s, review, study, actions) for s in SYMBOLS)
    pins = [f'{label} · {key}' for label, key in study["pins"].items()]
    pins += [f'Warehouse pin · {review["inputs"]["warehouse"]["pin_sha256"]}',
             f'Cross-provider review · {digest(json_bytes(review))}', f'Delivery report · {fingerprint}']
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
    One basis point (bp) equals 0.01%. {note}</p><div class="grid">{cards}</div>
    <section><b>Cross-provider check · {escape(review["status"])}</b>
    {_details("Study findings", study["issues"])}
    {_details("Cross-provider findings", review["blockers"] + review["warnings"])}</section>
    <h2>Collection and recovery</h2><section>{_operations(delivery)}
    <p>This is a dated observation. A local restore alone leaves the current Pi export unverified.</p></section>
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
    parser.add_argument("--paired-inventory")
    parser.add_argument("--dividend-inventory")
    args = vars(parser.parse_args())
    out = args.pop("out").expanduser()
    parent = out.parent.resolve(strict=True)
    if (out.suffix.lower() != ".html" or parent.is_relative_to(args["home"].resolve())
            or any((folder / ".git").exists() for folder in (parent, *parent.parents))):
        parser.error("Choose a new private .html file outside Git and the archive")
    _private_page(parent / out.name, collect(**args))
