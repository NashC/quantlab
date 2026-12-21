"""Strategy configuration with optional local historical execution."""

import base64
import hashlib
from html import escape
from pathlib import Path


_SCRIPT = """
'use strict';
const form = document.querySelector('form'), fields = form.elements;
const note = document.querySelector('#note'), file = document.querySelector('#file');
const token = document.querySelector('meta[name=quantlab-token]')?.content;
const button = id => document.getElementById(id);
let version = 0, checked = '', busy = false;
function clearResult() {
  version++;
  checked = '';
  button('hash').textContent = '';
  button('report').hidden = true;
  button('report').removeAttribute('srcdoc');
  button('status').textContent = '';
  button('run').disabled = true;
}
function spec() {
  return {schema:1, symbol:fields.symbol.value, reserve:'BIL', signal:fields.signal.value,
    ...(fields.signal.value === 'volatility' ? {target_pct:fields.target_pct.valueAsNumber} : {}),
    lookback:Number(fields.lookback.value), cap_pct:fields.cap_pct.valueAsNumber,
    fee_bp:fields.fee_bp.valueAsNumber, rebalance:'monthly', fill:'next_close'};
}
function preview() {
  clearResult();
  const s = spec(), vol = s.signal === 'volatility';
  fields.target_pct.disabled = !vol;
  fields.target_pct.parentElement.hidden = !vol;
  fields.symbol.setCustomValidity(s.symbol === 'BIL' ? 'Choose an ETF other than BIL.' : '');
  const condition = s.signal === 'trend' ?
    'the total-return index exceeds its ' + s.lookback + '-session moving average' :
    'the trailing ' + s.lookback + '-session total return is positive';
  document.querySelector('output').textContent = !form.matches(':valid') ?
    'Check the ticker and whole-number limits. BIL is reserved for cash.' : vol ?
    'Size ' + s.symbol + ' to target ' + s.target_pct + '% annual volatility using ' + s.lookback +
    ' daily returns, capped at ' + s.cap_pct + '%. Hold the rest in BIL.' :
    'If ' + condition + ', hold ' + s.cap_pct + '% ' + s.symbol + ' and ' + (100-s.cap_pct) +
    '% BIL. Otherwise hold 100% BIL.';
}
async function request(action) {
  if (!token || busy) return;
  const replay = action === 'replay', digest = button('digest');
  if (!(replay ? digest.reportValidity() : form.reportValidity())) return;
  const data = replay ? {action,sha256:digest.value} : {action,spec:spec()};
  if (action === 'run' && checked.spec !== JSON.stringify(data.spec)) return;
  if (action === 'run') data.preflight_sha256 = checked.hash;
  clearResult();
  const ticket = version;
  busy = true;
  button('check').disabled = button('replay').disabled = true;
  const status = button('status');
  status.textContent = action === 'check' ? 'Checking the dataset…' : 'Verifying historical accounts…';
  try {
    const response = await fetch('/api/strategy',{method:'POST',redirect:'error',
      headers:{'Content-Type':'application/json','X-QuantLab-Token':token},body:JSON.stringify(data)});
    const result = await response.json();
    if (ticket !== version) return;
    if (!response.ok || result.state === 'BLOCKED') {
      status.textContent = result.message || result.error || 'Dataset blocked.';
      return;
    }
    if (action === 'check' && result.state === 'READY' && /^[a-f0-9]{64}$/.test(result.preflight_sha256)) {
      checked = {spec:JSON.stringify(data.spec), hash:result.preflight_sha256};
      button('run').disabled = false;
      status.textContent = result.message || 'Dataset ready.';
    } else if (action !== 'check' && result.state === (replay ? 'REPLAY_VERIFIED' : 'EXPLORATORY') &&
               /^[a-f0-9]{64}$/.test(result.sha256) && (!replay || result.sha256 === data.sha256) &&
               typeof result.html === 'string' && result.html) {
      digest.value = result.sha256;
      if (/^[a-f0-9]{64}$/.test(result.report_sha256)) {
        button('hash').textContent = 'Report SHA-256 · ' + result.report_sha256;
      }
      status.textContent = result.message || result.state;
      button('report').srcdoc = result.html;
      button('report').hidden = false;
    } else throw Error();
  } catch {
    if (version === ticket) status.textContent = 'No verified result. Check the local studio and retry.';
  } finally {
    busy = false;
    button('check').disabled = button('replay').disabled = false;
  }
}
for (const action of ['check','run','replay']) button(action).onclick = () => request(action);
button('digest').oninput = clearResult;
form.addEventListener('input', () => {note.textContent = ''; preview();});
form.addEventListener('submit', e => {
  e.preventDefault();
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(spec(), null, 2)], {type:'application/json'}));
  link.download = 'strategy.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  note.textContent = 'Download requested. Browser runs freeze settings automatically.';
});
document.querySelector('#open').onclick = () => file.click();
file.onchange = async () => {
  const input = file.files[0];
  file.value = '';
  if (!input) return;
  try {
    const ticket = version;
    if (input.size > 4096) throw Error();
    const text = await input.text(), s = JSON.parse(text);
    if (ticket !== version) return;
    const vol = s.signal === 'volatility';
    if (!s || Object.keys(s).length !== (vol ? 10 : 9) || text.split(':').length !== (vol ? 11 : 10) ||
        (vol && (!Number.isInteger(s.target_pct) || s.target_pct < 1 || s.target_pct > 50)) ||
        s.schema !== 1 || s.reserve !== 'BIL' || !['momentum','trend','volatility'].includes(s.signal) ||
        s.rebalance !== 'monthly' || s.fill !== 'next_close' ||
        typeof s.symbol !== 'string' || !/^[A-Z][A-Z0-9]{0,9}$/.test(s.symbol) || s.symbol === 'BIL' || ![63,126,252].includes(s.lookback) ||
        !Number.isInteger(s.cap_pct) || s.cap_pct < 1 || s.cap_pct > 100 ||
        !Number.isInteger(s.fee_bp) || s.fee_bp < 0 || s.fee_bp > 100) throw Error();
    if (vol) fields.target_pct.value = s.target_pct;
    for (const key of ['symbol','signal','lookback','cap_pct','fee_bp']) fields[key].value = s[key];
    preview();
    note.textContent = 'Opened the saved rule.';
  } catch {
    note.textContent = 'Unsupported strategy file. Your settings are unchanged.';
  }
};
if (token && location.hash) {
  const selected = /^#symbol=([A-Z][A-Z0-9]{0,9})$/.exec(location.hash);
  fields.symbol.value = selected && selected[1] !== 'BIL' ? selected[1] : '';
  note.textContent = fields.symbol.value ?
    'Selected ' + fields.symbol.value + '. Check the full 2015–2025 history including warm-up before running.' :
    'Unsupported archive selection. Enter a valid ETF ticker.';
}
preview();
"""


def render(token=None):
    auth = f'<meta name="quantlab-token" content="{escape(token, quote=True)}">' if token else ""
    network = "connect-src 'self'; frame-src about:;" if token else ""
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    pin = script_hash()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
{auth}<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; {network} style-src 'unsafe-inline'; script-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<title>Strategy studio · QuantLab</title><style>{css}
main,header>div{{max-width:840px}}main{{padding:32px 0}}
form{{padding:clamp(14px,3vw,28px);background:var(--paper);border:1px solid var(--line);border-radius:14px}}
.grid-rule{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:18px}}
form label:not([hidden]){{display:grid;gap:6px;font-weight:600}}
form input,form select,form button{{font-size:16px;padding:10px;min-height:46px;max-width:100%}}
form input,form select{{width:100%;min-width:0}}
output,code{{display:block;padding:16px;background:var(--wash);border-radius:8px;overflow-wrap:anywhere}}
output{{margin:24px 0 12px;color:var(--a);font-weight:600}}
code{{white-space:normal}}form button{{margin:6px 4px 0 0}}form button[type=submit]{{background:#126353;color:white}}
#note{{color:var(--dim);margin-top:10px}}
#live button,#digest{{font-size:16px;padding:10px;margin:6px 0;max-width:100%}}
#digest,iframe{{width:100%}}iframe{{border:0;height:78vh}}
#status{{overflow-wrap:anywhere}}
</style></head><body><header><div><strong>QuantLab</strong><span>Rule studio</span></div></header>
<main><div class="period">Historical exploration · 2017–2025</div>
<h1>Monthly strategies</h1>
<p>Each month-end signal sets a target for the next trading session’s close.
Compare with buy-and-hold and monthly rebalancing at the chosen ETF target.</p>
<form><div class="grid-rule">
<label>ETF ticker<input name="symbol" value="SPY" pattern="[A-Z][A-Z0-9]{{0,9}}" required></label>
<label>Signal<select name="signal"><option value="momentum">Momentum</option><option value="trend">Moving average</option><option value="volatility">Volatility targeting</option></select></label>
<label hidden>Annual volatility (%) · 1–50<input name="target_pct" type="number" min="1" max="50" required value="10"></label>
<label>Lookback in sessions<select name="lookback"><option>63</option><option>126</option><option selected>252</option></select></label>
<label>ETF cap (%) · 1–100<input type="number" name="cap_pct" min="1" max="100" required value="80"></label>
<label>Cost per dollar traded (bp) · 0–100<input type="number" name="fee_bp" min="0" max="100" required value="5"></label>
</div><output aria-live="polite"></output>
<button type="submit">Download strategy.json</button>
<button type="button" id="open">Open saved rule</button>
<div role="status" id="note"></div></form>
<input hidden type="file" id="file" accept=".json" aria-label="Strategy file">
<section id="live" {"" if token else "hidden"}><h2>Historical backtest</h2>
<p>Check both holdings and warm-up data before running. No orders are sent.</p>
<button id="check">Check dataset</button> <button id="run" disabled>Run backtest</button>
<p><label for="digest">Saved result SHA-256</label>
<input id="digest" pattern="[a-f0-9]{{64}}" required autocomplete="off">
<button id="replay">Replay result</button></p>
<p id="status" role="status"></p><p id="hash" style="overflow-wrap:anywhere"></p>
<iframe sandbox="" title="Historical comparison" hidden id="report"></iframe></section>
<h2>Command line for P56 holdings</h2><p>From the folder containing the download, set P56_RESULT to the retained P56 result hash.
This command uses the original SPY, QQQ, GLD and EFA universe.</p>
<code>quantlab explore studio-rule freeze --spec strategy.json --transfer-sha256 "$P56_RESULT"</code>
<p>Set PLAN to the freeze digest and run from the same clean revision.</p>
<code>quantlab explore studio-rule run --sha256 "$PLAN"</code>
<p>Set RESULT to the returned result digest to reproduce it.</p>
<code>quantlab explore studio-rule replay --sha256 "$RESULT"</code>
</main><script>{_SCRIPT}</script></body></html>"""


def script_hash():
    return base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
