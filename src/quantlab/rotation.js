'use strict';
const el = id => document.getElementById(id);
const form = document.querySelector('form');
const names = id => el(id).value.trim().toUpperCase().split(/[,\s]+/).filter(Boolean).sort();
function settings() {
  return {schema:1, symbols:names('symbols'), equities:names('equities'), frequency:el('frequency').value,
    lookback:Number(el('lookback').value), top_n:el('top_n').valueAsNumber,
    equity_cap_pct:el('equity_cap_pct').valueAsNumber, fee_bp:el('fee_bp').valueAsNumber};
}
let check = null, version = 0;
function reset() {
  version++;
  check = null;
  el('run').disabled = true;
  el('report').hidden = true;
  el('report').removeAttribute('srcdoc');
  el('status').textContent = '';
}
form.oninput = reset;
form.onsubmit = event => event.preventDefault();
el('digest').oninput = reset;
async function send(action) {
  const replay = action === 'replay';
  if (!(replay ? el('digest') : form).reportValidity()) return;
  const data = replay ? {action, sha256:el('digest').value} : {action, spec:settings()};
  if (action === 'run') data.preflight_sha256 = check;
  reset();
  const current = version;
  el('check').disabled = el('replay').disabled = true;
  el('status').textContent = 'Verifying inputs and accounts…';
  try {
    const response = await fetch('/api/strategy', {method:'POST',redirect:'error',headers:{
      'Content-Type':'application/json','X-QuantLab-Token':document.querySelector('[name=quantlab-token]').content
    },body:JSON.stringify(data)});
    const result = await response.json();
    if (current !== version) return;
    el('status').textContent = result.message || result.error;
    if (!response.ok || result.state === 'BLOCKED') return;
    if (result.state === 'READY') {
      check = result.preflight_sha256;
      el('run').disabled = false;
    } else {
      el('digest').value = result.sha256;
      el('report').srcdoc = result.html;
      el('report').hidden = false;
      el('status').textContent += ' Report SHA-256 · ' + result.report_sha256;
    }
  } catch {
    if (current === version) el('status').textContent = 'Studio unavailable. Check your local server.';
  } finally {
    el('check').disabled = el('replay').disabled = false;
  }
}
for (const action of ['check','run','replay']) el(action).onclick = () => send(action);
