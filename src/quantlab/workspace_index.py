"""Private, script-free index of independent Treasury and fixed-weight study handoffs."""

import os
from html import escape
from pathlib import Path
from urllib.parse import quote, unquote

from quantlab.study_bridge import validate_card

_TITLES = {"Q1": "Treasury substitution", "Q2": "Fixed SPY / BIL"}
_QUESTIONS = {
    "Q1": "Does moving 20% of the portfolio from SPY to IEF soften losses enough to justify any lost growth?",
    "Q2": "How do growth and drawdown change as the initial share invested in SPY rises?",
}
_STATES = {
    "MISSING": "Evidence missing", "BLOCKED": "Blocked", "OWNER_REVIEW": "Ready for owner review",
    "APPROVED": "Release approved", "REGISTERED": "Registered", "REPLAY_FAILED": "Replay failed",
    "REVIEW": "Price paths under review", "COMPLETE": "Replay verified",
}
_LINKS = {
    "review": "Combined evidence review", "command": "Treasury command center",
    "designer": "Experiment designer", "registry": "Research registry",
    "Q1": "Q1 decision report", "Q2": "Q2 decision report",
}


def _check_href(href):
    """Use one canonical encoding. Fragments are added by the index, never by a caller."""
    if not isinstance(href, str):
        raise ValueError("Expected a relative local HTML page")
    path = unquote(href, errors="strict")
    if (not path.endswith(".html") or path.startswith("/") or ":" in path or "\\" in path
            or any(ord(char) < 32 or ord(char) == 127 for char in path)
            or quote(path) != href or os.path.normpath(path) != path):
        raise ValueError("Expected a relative local HTML page")
    return href


def local_href(index_path, target_path):
    """Link a separate existing HTML export without copying it into the bundle."""
    index, target = Path(index_path).resolve(), Path(target_path)
    if target.is_symlink() or not target.is_file() or target.resolve() == index:
        raise ValueError("Choose a separate regular HTML file")
    return _check_href(quote(os.path.relpath(target.resolve(), index.parent)))


def _link(links, key, fragment=""):
    label = _LINKS[key]
    if key not in links:
        return f'<span class="missing">{label} · Unavailable</span>'
    href = escape(_check_href(links[key]) + fragment)
    return f'<a data-page="{key}" href="{href}">{label}</a>'


def _tone(status):
    return "blocked" if status in {"BLOCKED", "REPLAY_FAILED", "REVIEW"} else (
        "pass" if status == "COMPLETE" else "unverified")


def _choice(card):
    q, status = card["question"], card["status"]
    return f"""<a id="{q}" href="#{q}" aria-controls="study-{q}">
    <strong>{q} · {_TITLES[q]}</strong>
    <span class="state {_tone(status)}">{_STATES[status]}</span>
    <span class="step">{escape(card['next_step'])}</span></a>"""


def _study(card, links):
    q, scope = card["question"], card["scope"]
    treasury = q == "Q1"
    method = "Adjusted closes" if treasury else "Reconstructed returns"
    action = _link(links, "command" if treasury else "designer")
    findings = [f'<li>{escape(line)}</li>' for line in card["issues"]]
    issues = ""
    if findings:
        issues = "<ul>" + "".join(findings[:3]) + "</ul>"
        if len(findings) > 3:
            issues += (f"<details><summary>{len(findings) - 3} more findings</summary>"
                       f"<ul>{''.join(findings[3:])}</ul></details>")
    sources = dict(workflow=card["workflow"], revision=card["revision"], **card["pins"],
                   fingerprint=card["fingerprint"])
    rows = "".join(f"<dt>{key.capitalize()}</dt><dd><code>{escape(value)}</code></dd>"
                   for key, value in sources.items())
    sample = '<span class="scope">Synthetic rehearsal</span>' if card["synthetic"] else ""
    return f"""<section id="study-{q}" aria-labelledby="heading-{q}">
    <div class="heading"><span class="state {_tone(card['status'])}">{q} · {_STATES[card['status']]}</span>
    {sample}</div>
    <h2 id="heading-{q}">{_QUESTIONS[q]}</h2>
    <p class="scope">{' / '.join(scope['symbols'])} · Buy and hold · {method}<br>
    {escape(scope['start'])} to {escape(scope['through'])}</p>
    <div class="detail"><h3>Next step</h3>
    <p>{escape(card['next_step'])}</p>{issues}</div>
    <div class="pages">{_link(links, 'review', '#' + q)}{action}{_link(links, q)}</div>
    <details class="sources"><summary>Evidence IDs and revision</summary><dl>{rows}</dl></details>
    </section>"""


def render(cards, links):
    """Show a matched pair. Keep owner statements and underlying ledgers out of this page."""
    first, second = cards
    for card in (first, second):
        validate_card(card)
    if ([first["question"], second["question"]] != ["Q1", "Q2"]
            or first["synthetic"] != second["synthetic"] or first["revision"] != second["revision"]
            or any(first["pins"].get(k) != second["pins"].get(k) for k in ("review", "snapshot"))):
        raise ValueError("Expected Q1 and Q2 from one evidence review and revision")
    if not links.keys() <= _LINKS.keys():
        raise ValueError("Unexpected workspace link")
    label = "Synthetic rehearsal · Invented inputs" if first["synthetic"] else "Private research · Offline"
    css = Path(__file__).with_name("history_dashboard.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy"
          content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <meta name="referrer" content="no-referrer">
    <title>Research workspace · QuantLab</title><style>{css}{_STYLE}</style></head>
    <body><main><header><div class="brand"><strong>QuantLab</strong>{label}</div>
    <div class="heading"><h1>Research workspace</h1>{_link(links, 'registry')}</div>
    <p>Select a question to inspect its evidence and next step.</p></header>
    <div class="workspace"><nav aria-label="Study questions">{_choice(first)}{_choice(second)}</nav>
    {_study(first, links)}{_study(second, links)}</div>
    <footer><p>This snapshot grants no permission to run a study. Each question requires separate approval
    and registration. Refresh the review when inputs change.</p></footer>
    </main></body></html>"""


_STYLE = """
body{font-size:15px}
main{width:min(1000px,92%)}
.workspace{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:18px;align-items:start;margin:22px 0}
nav{display:grid;gap:12px}
nav a{display:block;padding:var(--pad);border:1px solid var(--rule);border-radius:16px;scroll-margin-top:1rem;
  text-decoration:none;color:var(--ink);background:var(--panel)}
nav a:hover strong{text-decoration:underline}
nav strong{display:block;letter-spacing:-.025em;font-size:18px;margin-bottom:8px}
nav .step{display:block;color:var(--muted);margin-top:10px;font-size:14px}
section{margin:0;padding:var(--pad)}
section h2{margin:10px 0;line-height:1.24;font-size:clamp(21px,2.3vw,26px)}
.scope,.missing{color:var(--muted);font-size:14px}
.detail{margin:20px 0 10px;padding:16px}
.detail h3{margin-bottom:6px;font-size:16px}
.detail ul{margin:10px 0 0;padding-left:16px}
.pages{display:flex;flex-wrap:wrap;gap:0 18px;padding-bottom:10px}
.pages>*,header a{display:flex;align-items:center;min-height:44px;font-weight:600;font-size:14px}
.pages .missing{font-weight:400}
.sources[open]{padding-bottom:0}
.sources dl{display:grid;grid-template-columns:110px minmax(0,1fr);gap:8px;font-size:14px}
code{font-size:13px}
@supports selector(:has(*)){
  nav:not(:has(#Q2:target)) #Q1,#Q2:target{border-color:var(--accent);box-shadow:inset 3px 0 0 var(--accent)}
  nav:not(:has(#Q2:target)) ~ #study-Q2,nav:has(#Q2:target) ~ #study-Q1{display:none}
}
@media(max-width:720px){
  .workspace{grid-template-columns:100%;gap:12px;margin:16px 0}
  nav{gap:8px}
  nav a{padding:12px 14px}
  nav strong{font-size:16px;margin-bottom:4px}
  nav .step{margin-top:5px}
  .sources dl{display:block}
  dd+dt{margin-top:8px}
}
"""
