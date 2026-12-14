"""Offline experiment prerequisites. Never submit a decision or run a study."""

import json
from datetime import date
from html import escape
from pathlib import Path

from quantlab import registry, study_registration
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.dashboard import archived
from quantlab.history import _blob, _directory, verify
from quantlab.history_qualification import qualify
from quantlab.history_release import verify_release


def _trend(home):
    def state(status, action):
        return dict(study="trend-v1", status=status, action=action)

    if not (home / "runs").exists():
        return state("Unknown", "Locate the original private journal and release authority before any action.")
    counts, entries = registry.history(home)
    if counts["pending"]:
        return state("Pending replay", "Verify the existing frozen result on its original revision. Outcome withheld.")
    for receipt in entries:
        if receipt["operation"] != "evaluate":
            continue
        view = archived(home, receipt["run_id"], registry=True)
        decision = view.get("ownerDecision", {}).get("owner_disposition")
        if decision == "stop":
            return state("Archived", "The owner recorded a stop. Preserve the verified run and replay.")
        if decision == "finish":
            return state("Reviewed", "Follow the recorded decision and sealed schedule. The historical period is used.")
        if decision == "fix":
            return state("Review requested", "Investigate the archived run privately. Preserve the original claim.")
        return state("Owner review", "Review the matched replay and record a disposition in the original checkout.")
    if counts["evaluate"]:
        return state("Check claim", "Inspect the original release authority for an interrupted or failed attempt.")
    return state("Check journal", "Verify the freeze and claim records in the original checkout before proceeding.")


def _fund(report, symbol, sessions):
    item = report["funds"][symbol]
    events = report["independent_events"]["funds"][symbol]
    gaps = report["panel"]["gaps_by_symbol"][symbol]
    flags = [*events["flags"], *item["price_flags"], *item["volume"]["flags"]]
    native = report["current_assessment"]["funds"][symbol].get("validation") or {}
    flags.extend(row for row in native.get("flags", []) if report["start"] < row["date"] <= report["through"])
    issues = list(dict.fromkeys([*item["blockers"], *events["issues"]]))
    actions = []
    if gaps or any("retrieval" in s or "after the cutoff" in s for s in issues):
        actions.append("Check history-acquire inventory for an existing pair and verify its download times.")
    evidence = {k: (v["first"], v["through"]) for k, v in events["evidence"].items()}
    uncovered = {}
    for kind in ("dividends", "splits"):
        span = evidence.get(kind)
        end = report["through"] if kind == "dividends" else report["current_assessment"]["through"]
        uncovered[kind] = sum(day <= end and (not span or not span[0] <= day <= span[1]) for day in sessions)
    if uncovered["splits"]:
        cutoff = report["current_assessment"]["through"]
        actions.append(f"Obtain independent split history through {cutoff}, including periods with no splits.")
    if uncovered["dividends"] or any("cash gap" in s for s in events["issues"]):
        actions.append(f"Verify ex-date distributions through {report['through']} with action-evidence.")
    if any("scheduled" in s or "receipt" in s for s in events["issues"]):
        actions.append("Confirm scheduled payouts and review the original action receipts.")
    if flags or any("discrepancies" in s for s in issues):
        actions.append("Compare dated findings with action-review and action-resolution before requalification.")
    if item["status"] != "PASS" and not actions:
        actions.append("Check the original files against the scoped history qualify report and correct the source.")
    return dict(status=item["status"], issues=issues, gaps=gaps, actions=actions, evidence=evidence,
                uncovered_sessions=uncovered, overlap_returns_checked=events.get("overlap_returns_checked", 0),
                volume=item["volume"]["status"], returns_checked=events["returns_checked"],
                flags=sorted({(entry["date"], entry["reason"]) for entry in flags}))


def assess(home, *, snapshot=None, release=None, registration=None, events=None):
    study = assess_treasury(home, snapshot=snapshot, release=release, registration=registration, events=events)
    return dict(schema=1, treasury=study, trend=_trend(home))


def assess_treasury(home, *, snapshot=None, release=None, registration=None, events=None):
    """Check exactly one selected lineage. Never infer approval from an available file."""
    if sum(pin is not None for pin in (snapshot, release, registration)) > 1:
        raise ValueError("Choose one snapshot, release or registration")
    rules = study_registration.protocol()
    study = dict(study=rules["study"], first=rules["first_session"], last=rules["last_session"],
                 symbols=rules["symbols"], status="Blocked", funds={}, issues=[], pins={},
                 checks=dict(qualification="Waiting", approval="Waiting", registration="Waiting"),
                 action="Select a historical snapshot or prepare a paired capture with history-acquire.")
    if registration is not None or release is not None:
        if events is None:
            raise ValueError("Supply --events for approval or registration replay")
        if registration is not None:
            _, approved = study_registration.verified_inputs(home, registration, events)
            release = approved["release_sha256"]
            study["pins"]["registration"] = registration
        else:
            approved = verify_release(home, release, evidence=events)
        study["pins"].update(release=release, snapshot=approved["snapshot_sha256"])
        if (approved["first_session"], approved["last_session"]) != (study["first"], study["last"]):
            study["issues"].append(f"Released interval · {approved['first_session']} → {approved['last_session']}")
        missing = sorted(set(study["symbols"]) - set(approved["symbols"]))
        if missing:
            study["issues"].append("Missing from release · " + ", ".join(missing))
        if study["issues"]:
            study["checks"]["qualification"] = "Blocked"
            study["issues"].insert(0, "Release does not match the required dates and funds")
            study["action"] = "Qualify the exact study window and all three funds before requesting approval."
            return study
        snapshot = approved["snapshot_sha256"]
        # Reuse the exact report whose bytes were just checked by verify_release.
        report = json.loads(_blob(_directory(home / "history") / "objects", approved["qualification_sha256"]))
    elif snapshot is not None:
        # Never shorten the study to fit a stale snapshot. Verify its complete
        # archive before reporting the cutoff as a recoverable readiness issue.
        header = json.loads(_blob(_directory(home / "history") / "snapshots", snapshot))
        if header["through"] < study["last"]:
            checked = verify(home, snapshot, current=True)
            study["pins"]["snapshot"] = snapshot
            study["cutoff"] = checked["through"]
            study["checks"]["qualification"] = "Blocked"
            study["issues"].append(f"Capture ends {study['cutoff']} before the required {study['last']} close.")
            study["action"] = "Select a later complete capture. The original study dates stay fixed."
            return study
        report = qualify(home, snapshot, evidence=events, symbols=study["symbols"],
                         start=date.fromisoformat(study["first"]), through=date.fromisoformat(study["last"]))
    else:
        if events is not None:
            raise ValueError("Select a snapshot, release or registration to check with --events")
        return study
    study["pins"]["snapshot"] = snapshot
    study["cutoff"] = report["current_assessment"]["through"]
    study["expected_returns"] = report["panel"]["expected_returns"]
    study["pins"]["qualification"] = digest(json_bytes(report))
    if report["independent_events"]["evidence_sha256"]:
        study["pins"]["evidence"] = report["independent_events"]["evidence_sha256"]
    start, cutoff = date.fromisoformat(study["first"]), date.fromisoformat(study["cutoff"])
    sessions = [s.date().isoformat() for s in xnys(start, cutoff).sessions_in_range(start, cutoff)[1:]]
    study["funds"] = {s: _fund(report, s, sessions) for s in study["symbols"]}
    study["issues"] = list(report["blockers"])
    if report["current_assessment"]["provider"] != "Marilux":
        study["issues"].append("Study requires paired Marilux prices")
    if report["status"] != "PASS" or study["issues"]:
        study["checks"]["qualification"] = "Blocked"
        study["action"] = "Resolve the findings below and rerun history qualify on one consistent capture."
        return study
    study["checks"]["qualification"] = "Passed"
    if release is None:
        study["action"] = "Select an existing approved release or review the exact qualification before history release."
        return study
    study["checks"]["approval"] = "Verified"
    if registration is None:
        study["action"] = "Select the matching registration or review market-study template before owner registration."
        return study
    study["checks"]["registration"] = "Verified"
    study["status"] = "Ready"
    study["action"] = "The selected inputs passed replay. Use market-study execute on a clean checkout with this registration and evidence."
    return study


def _findings(messages):
    return "<ul>" + "".join(f"<li>{escape(message)}</li>" for message in messages) + "</ul>" if messages else ""


def _card(symbol, fund, expected):
    gaps = [f'{g["first"]} → {g["last"]} · {g["sessions"]:,} missing closes' for g in fund["gaps"]]
    flags = [f'{day} · {reason.replace("_", " ")}' for day, reason in fund["flags"]]
    spans = []
    for kind in ("dividends", "splits"):
        period = fund["evidence"].get(kind)
        text = "Missing" if not period else " → ".join(dict.fromkeys(period))
        missing = fund["uncovered_sessions"][kind]
        suffix = f" · {missing:,} uncovered" if missing else ""
        spans.append(f"<p>{kind.title()} · {escape(text)}{suffix}</p>")
    overlap = fund["overlap_returns_checked"]
    detail = f" · {overlap:,} in partial coverage" if overlap else ""
    details = ""
    if gaps or flags:
        counts = " · ".join(f"{n} {label}{'s' if n != 1 else ''}" for n, label in (
            (len(gaps), "gap"), (len(flags), "flag")) if n)
        details = (f'<details><summary>{counts}</summary>'
                   f'{_findings(gaps + flags)}</details>')
    return f"""<div class="asset"><div class="heading"><h3>{symbol}</h3>
      <b class="{fund['status']}">{fund['status'].title()}</b></div>
      <p>{fund['returns_checked']:,} / {expected:,} full-window returns checked{detail}</p>
      <p>Volume · {fund['volume'].title()}</p>
      {''.join(spans)}
      {_findings(fund['issues'])}{details}
      {''.join(f'<p class="task">{escape(a)}</p>' for a in fund['actions'])}</div>"""


def render(report):
    study, trend = report["treasury"], report["trend"]
    css = Path(__file__).with_name("history_dashboard.css").read_text()
    checks = "".join(f'<div><dt>{k.title()}</dt><dd>{v}</dd></div>' for k, v in study["checks"].items())
    funds = "".join(_card(symbol, entry, study["expected_returns"]) for symbol, entry in study["funds"].items())
    pins = "".join(f'<p>{name.title()} · <code>{escape(key)}</code></p>' for name, key in study["pins"].items())
    caption = "Selected records"
    if "cutoff" in study:
        caption += f" · Capture through {study['cutoff']}"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>QuantLab · Research readiness</title><style>{css}
section {{ padding:var(--pad) }}
.steps,.assets {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; margin-top:20px }}
.steps div,.asset {{ background:var(--bg); border-radius:10px; padding:16px }}
.steps dd {{ font-size:19px; font-weight:600 }}
.asset p,.note {{ color:var(--muted); margin-top:6px }}
.asset .task {{ color:var(--ink); margin-top:12px }}
.PASS,.Ready {{ color:var(--good) }}
.BLOCKED,.Blocked {{ color:var(--warning) }}
section>details {{ margin-top:16px }}
@media(max-width:800px) {{ .assets,.steps {{ grid-template-columns:1fr }}
.steps div {{ display:flex; align-items:center; justify-content:space-between }} }}
</style></head><body><main>
<header><div class="brand"><strong>QuantLab</strong>Offline · Read only</div>
<h1>Research readiness</h1><p>Selected evidence only. This check never runs a portfolio.</p></header>
<section id="treasury"><div class="heading"><h2>Treasury substitution</h2>
<h3 class="{study['status']}">{study['status']}</h3></div>
<p class="note">{study['first']} → {study['last']} · {' / '.join(study['symbols'])} · Retrospective</p>
<dl class="steps">{checks}</dl><h4>Next step</h4><p>{escape(study['action'])}</p>
{_findings(study['issues'])}
{f'<div class="assets">{funds}</div>' if funds else ''}
{f'<details><summary>{caption}</summary>{pins}</details>' if pins else ''}
</section>
<section id="trend"><div class="heading"><h2>Weekly trend · v1</h2><h3>{trend['status']}</h3></div>
<p>{escape(trend['action'])}</p></section>
<footer>Live collector and backup health are tracked separately. Refresh this page by repeating the check.</footer>
</main></body></html>"""


def arguments(commands):
    command = commands.add_parser("readiness", help="Check private experiment prerequisites without scoring")
    pin = command.add_mutually_exclusive_group()
    for name in ("snapshot", "release", "registration"):
        pin.add_argument("--" + name, help="Full SHA-256 ID")
    command.add_argument("--events", type=Path, help="Independent evidence directory")
    command.add_argument("--json", action="store_true", help="Export machine-readable status instead of HTML")


def run(args, home):
    output = assess(home, snapshot=args.snapshot, release=args.release,
                    registration=args.registration, events=args.events)
    print(json_bytes(output).decode() if args.json else render(output), end="")
    if output["treasury"]["status"] != "Ready":
        raise SystemExit(2)
