"""Local P60 configuration editor. No access to price data or execution."""

import base64
import hashlib
from pathlib import Path


_SCRIPT = """
'use strict';
const form = document.querySelector('form'), fields = form.elements;
const note = document.querySelector('#note'), file = document.querySelector('#file');
function spec() {
  return {schema:1, symbol:fields.symbol.value, reserve:'BIL', signal:'momentum',
    lookback:Number(fields.lookback.value), cap_pct:fields.cap_pct.valueAsNumber,
    fee_bp:fields.fee_bp.valueAsNumber, rebalance:'monthly', fill:'next_close'};
}
function preview() {
  const s = spec();
  document.querySelector('output').textContent = form.matches(':valid') ?
    'If the trailing ' + s.lookback + '-session total return is positive, hold ' +
    s.cap_pct + '% ' + s.symbol + ' and ' + (100-s.cap_pct) + '% BIL. Otherwise hold 100% BIL.' :
    'Enter whole numbers within the displayed limits.';
}
form.addEventListener('input', () => {note.textContent = ''; preview();});
form.addEventListener('submit', e => {
  e.preventDefault();
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(spec(), null, 2)], {type:'application/json'}));
  link.download = 'strategy.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  note.textContent = 'Download requested. Freeze the saved file before running a backtest.';
});
document.querySelector('#open').onclick = () => file.click();
file.onchange = async () => {
  const input = file.files[0];
  file.value = '';
  if (!input) return;
  try {
    if (input.size > 8192) throw Error();
    const text = await input.text(), s = JSON.parse(text);
    if (!s || Object.keys(s).length !== 9 || text.split(':').length !== 10 ||
        s.schema !== 1 || s.reserve !== 'BIL' || s.signal !== 'momentum' ||
        s.rebalance !== 'monthly' || s.fill !== 'next_close' ||
        !['SPY','QQQ','GLD','EFA'].includes(s.symbol) || ![63,126,252].includes(s.lookback) ||
        !Number.isInteger(s.cap_pct) || s.cap_pct < 1 || s.cap_pct > 100 ||
        !Number.isInteger(s.fee_bp) || s.fee_bp < 0 || s.fee_bp > 100) throw Error();
    for (const key of ['symbol','lookback','cap_pct','fee_bp']) fields[key].value = s[key];
    preview();
    note.textContent = 'Opened the saved rule.';
  } catch {
    note.textContent = 'Unsupported strategy file. Your settings are unchanged.';
  }
};
preview();
"""


def render():
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    pin = script_hash()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<title>Momentum rule · QuantLab</title><style>{css}
main,header>div{{max-width:840px}}main{{padding:32px 0}}
form{{padding:clamp(14px,3vw,28px);background:var(--paper);border:1px solid var(--line);border-radius:14px}}
.grid-rule{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:18px}}
form label{{display:grid;gap:6px;font-weight:600}}
form input,form select,form button{{font-size:16px;padding:10px;min-height:46px;max-width:100%}}
form input,form select{{width:100%;min-width:0}}
output,code{{display:block;padding:16px;background:var(--wash);border-radius:8px;overflow-wrap:anywhere}}
output{{margin:24px 0 12px;color:var(--a);font-weight:600}}
code{{white-space:normal}}form button{{margin:6px 4px 0 0}}form button[type=submit]{{background:#126353;color:white}}
#note{{color:var(--dim);margin-top:10px}}
</style></head><body><header><div><strong>QuantLab</strong><span>Rule studio</span></div></header>
<main><div class="period">Historical exploration · 2017–2025</div>
<h1>Monthly momentum</h1>
<p>Use the pinned P56 histories. Each month-end signal sets a target for the next trading session’s close.
Compare with buy-and-hold and monthly rebalancing at the chosen ETF target.</p>
<form><div class="grid-rule">
<label>ETF<select name="symbol"><option>SPY</option><option>QQQ</option><option>GLD</option><option>EFA</option></select></label>
<label>Lookback in sessions<select name="lookback"><option>63</option><option>126</option><option selected>252</option></select></label>
<label>ETF target (%) · 1–100<input type="number" name="cap_pct" min="1" max="100" required value="80"></label>
<label>Cost per dollar traded (bp) · 0–100<input type="number" name="fee_bp" min="0" max="100" required value="5"></label>
</div><output aria-live="polite"></output>
<button type="submit">Download strategy.json</button>
<button type="button" id="open">Open saved rule</button>
<div role="status" id="note"></div></form>
<input hidden type="file" id="file" accept=".json" aria-label="Strategy file">
<h2>Freeze the rule</h2><p>From the folder containing the download, set P56_RESULT to the retained P56 result hash.
This page only prepares a file. It never starts a test or places orders.</p>
<code>quantlab explore studio-rule freeze --spec strategy.json --transfer-sha256 "$P56_RESULT"</code>
<p>Set PLAN to the freeze digest and run from the same clean revision.</p>
<code>quantlab explore studio-rule run --sha256 "$PLAN"</code>
<p>Set RESULT to the returned result digest to reproduce it.</p>
<code>quantlab explore studio-rule replay --sha256 "$RESULT"</code>
</main><script>{_SCRIPT}</script></body></html>"""


def script_hash():
    return base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
