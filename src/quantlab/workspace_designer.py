"""Offline SPY/BIL draft editor and read-only check against an existing approved dataset."""

import argparse
import json
import os
from decimal import Decimal
from html import escape
from pathlib import Path
import sys

from quantlab import research_engine, research_workflow
from quantlab.codec import digest, json_bytes
from quantlab.history_sources import _read, _unique
from quantlab.lineage import _provenance
from quantlab.study_bridge import q2_config, scope, validate_card


def draft(card):
    validate_card(card)
    if card["question"] != "Q2" or "registration" in card["pins"]:
        raise ValueError("The Treasury protocol and existing registrations are read-only")
    return dict(schema=1, decision="draft", handoff=card, config=q2_config())


def check(home, raw, *, release=None):
    """Check a new draft only. An explicit release requests a blank, verified plan template."""
    body = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(body, dict) or body.keys() != {"schema", "decision", "handoff", "config"}
            or type(body["schema"]) is not int or body["schema"] != 1 or body["decision"] != "draft"
            or not isinstance(body["handoff"], dict)):
        raise ValueError("Use the complete designer draft, never an owner plan or registration")
    card, config = body["handoff"], body["config"]
    draft(card)
    expected = scope("Q2")
    if card["scope"] != expected:
        raise ValueError("Use the exact Q2 dates, instruments and return convention")
    research_engine.validate_config(config, expected["symbols"])
    # Match portfolio labels to the equity percentages displayed in the designer.
    mixes = []
    for name, spec in config["portfolios"].items():
        if spec["frequency"] != expected["profile"]:
            raise ValueError("Q2 requires buy and hold")
        weight = Decimal(spec["weights"].get("SPY", "0"))
        pct = int(name[3:]) if name.startswith("spy") and name[3:].isdigit() else -1
        if not 0 <= pct <= 100 or name != f"spy{pct}" or weight != Decimal(pct) / 100:
            raise ValueError("Each mix name must match its whole SPY percentage")
        mixes.append(pct)
    if len(mixes) != 4 or config["benchmark"] != f"spy{sorted(mixes)[2]}" or config["stress"]:
        raise ValueError("Use four distinct mixes, the third as benchmark, and no additional stress windows")
    if release is None:
        return config
    if card["synthetic"] or card["status"] not in ("OWNER_REVIEW", "APPROVED"):
        raise ValueError("Refresh the workspace with eligible, non-synthetic evidence")
    pins = card["pins"]
    if release != pins.get("release", release):
        raise ValueError("The selected release differs from the approved draft")
    revision = _provenance()
    if revision["dirty"] is not False or revision["commit"] != card["revision"]:
        raise ValueError("Refresh the workspace on this clean revision before binding a release")
    report, _ = research_workflow.verify(home, release, current=True)
    inputs = report["inputs"]
    if (any(inputs[k] != expected[k] for k in ("symbols", "start", "through", "profile"))
            or inputs["snapshot"] != pins["snapshot"] or digest(json_bytes(report)) != pins["qualification"]):
        raise ValueError("The verified qualification, scope or snapshot differs from this draft")
    if _provenance() != revision:
        raise ValueError("Study environment changed during the draft check")
    return research_workflow.plan_template(release, config)


_STYLE = """
body {font-size:15px}
main {width:min(1000px,92%)}
section {padding:var(--pad)}
h1 {margin:14px 0 8px}
h2 {margin-bottom:8px}
.note,.mix span {color:var(--muted)}
.layout {display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px}
.layout section {margin-bottom:0}
.mix {display:grid;grid-template-columns:minmax(95px,1fr) 92px minmax(70px,.8fr);gap:10px;
  align-items:center;border-top:1px solid var(--rule);margin-top:12px;padding-top:12px}
.mix span {text-align:right}
.bar {height:8px;background:var(--gap);border-radius:3px;grid-column:1/-1}
.bar i {display:block;background:var(--good);height:100%;border-radius:3px}
.assumption {display:grid;grid-template-columns:1fr minmax(100px,40%);gap:10px;align-items:center;margin-top:12px}
input,button {font:inherit;font-size:16px;background:var(--panel);color:var(--ink);
  border:1px solid var(--muted);border-radius:8px;padding:8px;min-height:44px}
input {width:100%;min-width:0;text-align:right;font-variant-numeric:tabular-nums}
input[aria-invalid=true] {border:2px solid var(--warning)}
input:focus-visible,button:focus-visible {outline:2px solid var(--accent);outline-offset:3px}
button {font-weight:600;padding-inline:16px;cursor:pointer}
button:disabled {cursor:default;opacity:.6}
#save {color:var(--panel);background:var(--accent);border-color:var(--accent)}
.actions {display:flex;flex-wrap:wrap;gap:10px;margin-top:15px}
details {margin-top:16px}
pre {white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg);padding:12px;border-radius:8px;font-size:13px}
#feedback {font-weight:600;margin-bottom:6px}
@media(max-width:780px){.layout {display:block}}
@media(max-width:400px){.mix {grid-template-columns:1fr 72px 70px;gap:6px;font-size:14px}}
"""

_SCRIPT = r"""
"use strict";
const form = document.querySelector("form");
const base = JSON.parse(form.dataset.draft);
const fields = selector => Array.from(form.querySelectorAll(selector));
const weights = fields(".mix input"), terms = fields(".assumption input");
const save = document.querySelector("#save"), feedback = document.querySelector("#feedback");
const preview = document.querySelector("#preview");
function canonicalAmount(value) {
  const [dollars, decimals = ""] = value.split(".");
  const fraction = decimals.replace(/0+$/, "");
  return String(Number(dollars)) + (fraction ? "." + fraction : "");
}
function costUnits(value) {
  const [whole, fraction = ""] = value.split(".");
  return Number(whole) * 10000 + Number(fraction.padEnd(4, "0"));
}
function update() {
  const config = {...base.config, portfolios:{}};
  let error = "";
  let variant = false;
  function invalid(field, message) {
    field.setAttribute("aria-invalid", "true");
    if (!error) error = message;
  }
  weights.forEach((field, i) => {
    field.removeAttribute("aria-invalid");
    const w = Number(field.value);
    const valid = /^\d{1,3}$/.test(field.value) && w <= 100;
    const mix = field.closest(".mix");
    mix.querySelector("span").textContent = valid ? (100 - w) + "% BIL" : "—";
    mix.querySelector("i").style.width = valid ? w + "%" : "0";
    if (!valid) return invalid(field, "Use whole SPY percentages from 0 to 100.");
    if (i && w <= Number(weights[i - 1].value))
      return invalid(field, "Use four different SPY weights in ascending order.");
    variant ||= w !== Number(field.defaultValue);
    const name = "spy" + w;
    const pair = {};
    if (w) pair.SPY = String(w / 100);
    if (w < 100) pair.BIL = String((100 - w) / 100);
    config.portfolios[name] = {weights:pair, frequency:"buy_and_hold"};
    if (i === 2) config.benchmark = name;
  });
  terms.forEach(field => {
    field.removeAttribute("aria-invalid");
    const value = field.value;
    if (field.id === "rolling_sessions") {
      if (!/^[1-9]\d{0,5}$/.test(value)) return invalid(field, "Use a positive whole rolling length up to six digits.");
      config[field.id] = Number(value);
    } else {
      if (!/^\d{1,10}(\.\d{1,4})?$/.test(value) || (field.id === "starting_cash_usd" && !Number(value)))
        return invalid(field, "Enter positive cash and nonnegative costs with up to four decimal places.");
      config[field.id] = canonicalAmount(value);
    }
    variant ||= config[field.id] !== base.config[field.id];
  });
  if (costUnits(config.fee_bp) + costUnits(config.slippage_bp) >= 100000000)
    invalid(document.querySelector("#fee_bp"), "Combined fees and slippage must be below 10,000 bp.");
  save.disabled = Boolean(error);
  feedback.classList.toggle("warning", Boolean(error || variant));
  feedback.textContent = error || (variant ?
    "Exploratory variant · Only the exact Q2 proposal enters the workspace comparison." :
    "Q2 proposal · Compare 60% SPY with the 80% benchmark.");
  preview.textContent = error ? "Correct the draft to see the configuration." : JSON.stringify(config, null, 2);
  return error ? null : {...base, config};
}
form.addEventListener("input", update);
form.addEventListener("reset", event => {
  event.preventDefault();
  for (const field of [...weights, ...terms]) field.value = field.defaultValue;
  update();
});
save.addEventListener("click", () => {
  const data = update();
  if (!data) return;
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + "\n"], {type:"application/json"}));
  link.href = url;
  link.download = "q2-draft.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
});
update();
"""


def _form(card):
    body = draft(card)
    config = body["config"]
    mixes = "".join(
        f'<div class="mix"><label for="mix{i}">{label}</label>'
        f'<input id="mix{i}" inputmode="numeric" aria-label="{label} SPY percent" value="{name[3:]}" '
        f'aria-describedby="feedback"><span></span><div class="bar" aria-hidden="true"><i></i></div></div>'
        for i, (name, label) in enumerate(zip(config["portfolios"],
                                              ("Lower", "Comparison", "Benchmark", "Upper"), strict=True)))
    assumptions = "".join(
        f'<label class="assumption">{label}<input id="{key}" value="{config[key]}" aria-describedby="feedback" '
        f'inputmode="{"numeric" if key == "rolling_sessions" else "decimal"}"></label>'
        for key, label in (("starting_cash_usd", "Cash, USD"), ("fee_bp", "Fee, bp"),
                           ("slippage_bp", "Slippage, bp"), ("rolling_sessions", "Rolling sessions")))
    return f"""
<form data-draft="{escape(json_bytes(body).decode())}" autocomplete="off">
<div class="layout">
<section><div class="heading"><h2>Starting allocation</h2>
<div class="legend"><span>SPY</span><span>BIL</span></div></div>
<p class="note">Enter SPY percentages from low to high. The rest goes to BIL.</p>
{mixes}</section>
<section><h2>Assumptions</h2><p class="note">Buy and hold. Weights drift after entry.</p>
{assumptions}
<p class="note" style="margin-top:14px">Costs apply once at entry. One basis point equals 0.01%.</p></section>
</div>
<section><p id="feedback" role="status"></p>
<p class="note">Export saves the configuration and evidence references. Approval, registration and execution
remain separate owner decisions.</p>
<div class="actions"><button type="button" id="save" disabled>Download draft</button>
<button type="reset">Restore Q2 defaults</button></div>
<details><summary>Inspect configuration</summary><pre id="preview"></pre></details>
</section></form><script>{_SCRIPT}</script>"""


def render(card):
    validate_card(card)
    question = card["question"]
    locked = "registration" in card["pins"] or question == "Q1"
    title = "Treasury substitution" if question == "Q1" else "SPY and BIL allocation"
    mode = "Read only" if locked else "Draft designer"
    scope_info = card["scope"]
    message = "Synthetic exercise · Practice downloads cannot be used for a real release." if card["synthetic"] else ""
    content = ('<section><h2>Read only</h2><p>The Treasury protocol and registered plans are fixed. '
               'Return to the workspace to review the evidence.</p></section>' if locked else _form(card))
    css = Path(__file__).with_name("history_dashboard.css").read_text()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{question} · {mode} · QuantLab</title><style>{css}{_STYLE}</style></head><body>
<main><header><div class="brand"><strong>QuantLab</strong> Private research · Offline</div>
<div class="heading"><a href="index.html#{question}">← Research workspace</a><span class="state">{mode}</span></div>
<h1>{question} · {title}</h1>
<p>{escape(scope_info["start"])} – {escape(scope_info["through"])} · {escape(scope_info["convention"].title())} returns</p>
<p><b>{card["status"].replace("_", " ").title()}</b> · {escape(card["next_step"])}</p>
<p class="warning">{message}</p></header>{content}
<footer>Q1 uses a fixed Treasury protocol. Keep its adjusted prices separate from Q2’s reconstructed returns.
<details><summary>Evidence references</summary><dl>
<dt>Revision</dt><dd>{escape(card["revision"])}</dd>
{''.join(f'<dt>{escape(k.title())}</dt><dd>{escape(v)}</dd>' for k, v in card["pins"].items())}
</dl></details></footer></main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--release", help="Verify this approved release and emit a blank owner plan")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    args = parser.parse_args()
    try:
        result = check(args.home, _read(args.draft), release=args.release)
        config = result if args.release is None else result["config"]
        if config != q2_config():
            print("Exploratory variant. Only the exact Q2 proposal enters the workspace comparison.", file=sys.stderr)
        print(json_bytes(result).decode(), end="")
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, AttributeError) as exc:
        parser.exit(1, f"Draft check failed · {exc}\n")


if __name__ == "__main__":
    main()
