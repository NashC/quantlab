"""P54 shared request validation and score-free eligibility preview."""
from html import escape
from tempfile import TemporaryDirectory
from pathlib import Path

from quantlab import explore, explore_inputs, explore_variants
from quantlab.codec import json_bytes
from quantlab.historian import require


def validate(plan):
    require(isinstance(plan, dict) and plan.keys() == {"schema","question","variants"}
            and type(plan["schema"]) is int and plan["schema"] == 1, "Expected a version 1 batch")
    question = plan["question"]
    require(isinstance(question, str) and question.isprintable() and question.strip()
            and len(question) <= 100, "Enter a question of up to 100 characters")
    cases = plan["variants"]
    require(isinstance(cases,list) and 2 <= len(cases) <= 12, "Choose 2 to 12 variants")
    settings, names, seen = [], set(), set()
    for request in cases:
        config, addresses, sessions = explore_variants._configuration(request)
        used = request["benchmark"]["weights"].keys() | request["portfolio"]["weights"].keys()
        require(len(used) == len(addresses), "Remove funds with zero weight in both portfolios")
        key = (addresses, sessions, config["portfolios"]["benchmark"],
               request["starting_cash_usd"], request["fee_bp"])
        if settings:
            require(key == reference, "Use identical symbols, dates, benchmark, capital and fees")
        else:
            reference = key
        name = request["name"].strip().casefold()
        target = json_bytes(config["portfolios"]["portfolio"])
        require(name not in names and target not in seen, "Duplicate variant name or portfolio")
        names.add(name)
        seen.add(target)
        settings.append((config, addresses, sessions))
    return settings


def preview(root, plan, checkpoint, *, database=None, quality=None, bundle=None, handoff_sha256=None):
    validate(plan)
    return eligibility(root, plan["variants"][0], checkpoint, database=database, quality=quality,
                       bundle=bundle, handoff_sha256=handoff_sha256, title=plan["question"])


def eligibility(root, request, checkpoint, *, database=None, quality=None, bundle=None,
                handoff_sha256=None, title=None):
    """Assess the whole panel without creating a simulation or permanent pin."""
    from quantlab import explore_readiness
    addresses, days = explore_readiness._scope(request)
    if bundle is None:
        with TemporaryDirectory(dir=root) as temp:
            evidence = explore_readiness.assess(Path(temp), {"panel":request},
                                               database=database, quality=quality, shared=True)
        require(json_bytes(evidence["checkpoint"]) == json_bytes(checkpoint), "Reload the archive")
        report = evidence["studies"]["panel"]
        common = report["common_sessions"]
    else:
        data, _ = explore_inputs.read_bundle(bundle, handoff_sha256)
        require(json_bytes(data["checkpoint"]) == json_bytes(checkpoint), "Reload the archive")
        require(set(addresses) <= set(data["scope"]), "Outside the selected bundle")
        histories = [h for h in data["histories"] if f"{h['market']}:{h['code']}" in addresses]
        report, _ = explore.inspect_panel(dict(data, histories=histories, scope=addresses), days)
        common = len(report["common_sessions"])
    state = report["state"]
    body = [f"<h1>{escape(title or request['name'])}</h1><h2>{state}</h2>",
            f"<p>{days[0]} to {days[-1]} · {common} of {len(days)} sessions in common",
            f" · {checkpoint['responses']} source receipts</p>"]
    for name, row in report["instruments"].items():
        body.append(f"<h3>{escape(name)}</h3>")
        for label, field in (("Missing","missing_sessions"), ("Unusable","unusable_sessions"),
                             ("Blocked","blockers"), ("Warning","warnings")):
            if row.get(field):
                body.append(f"<p>{label} · {escape(', '.join(map(str,row[field])))}</p>")
    if state == "BLOCKED":
        body.append("<p>Review flagged events or choose a complete common window. No scores available.</p>")
    return dict(state=state, research_authorized=False, expected_sessions=len(days),
                common_sessions=common, checkpoint=checkpoint, html="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Batch readiness</title>
<style>body{font:1rem/1.6 system-ui;overflow-wrap:anywhere;color-scheme:light dark;
color:CanvasText;background:Canvas;margin:1.2rem}h1{font-size:1.4rem}</style><body>"""
                + "".join(body) + "</body></html>")
