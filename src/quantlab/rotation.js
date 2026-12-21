'use strict';
const el = id => document.getElementById(id);
const form = document.querySelector('form');
const names = id => el(id).value.trim().toUpperCase().split(/[,\s]+/).filter(Boolean).sort();
function settings() {
  return {schema:1, allocation:el('allocation').value, start_year:el("start_year").valueAsNumber, end_year:el("end_year").valueAsNumber, symbols:names('symbols'), equities:names('equities'), frequency:el('frequency').value,
    lookback:Number(el('lookback').value), top_n:el('top_n').valueAsNumber,
    equity_cap_pct:el('equity_cap_pct').valueAsNumber, fee_bp:el('fee_bp').valueAsNumber};
}
let check = null, version = 0;
if (location.hash.startsWith('#funds=')) {
  const funds = location.hash.slice(7).split(',');
  if (funds.length>=2 && funds.length<=11 && new Set(funds).size===funds.length &&
      funds.every(s=>/^[A-Z][A-Z0-9]{0,9}$/.test(s) && s!=='BIL')) {
    el('symbols').value = funds.join(', ');
    el('equities').value = funds.join(', ');
    el('top_n').value = Math.min(3,funds.length);
    el('status').textContent = 'All imported funds initially count as equities. Review classifications before checking.';
  }
}
function reset() {
  version++;
  check = null;
  el('run').disabled = true;
  el('report').hidden = true;
  el('report').removeAttribute('srcdoc');
  el('status').textContent = '';
}
form.oninput = () => {
  el('end_year').setCustomValidity(el('end_year').valueAsNumber < el('start_year').valueAsNumber
    ? 'Last year must be at least the first year.' : '');
  el('top_n').setCustomValidity(el('top_n').valueAsNumber > names('symbols').length
    ? 'Select no more funds than the universe contains.' : '');
  reset();
  el('lookback').disabled = el('frequency').disabled = el('mode').value === 'batch';
};
form.onsubmit = event => event.preventDefault();
el('digest').oninput = reset;
async function send(action) {
  const replay = action === 'replay';
  if (!(replay ? el('digest') : form).reportValidity()) return;
  const data = replay ? {action, sha256:el('digest').value} : {action, spec:settings(), batch:el('mode').value === 'batch'};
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
    if (action === 'check' && result.state === 'READY' && /^[a-f0-9]{64}$/.test(result.preflight_sha256)) {
      check = result.preflight_sha256;
      el('run').disabled = false;
    } else {
      if (result.state !== (replay ? 'REPLAY_VERIFIED' : 'EXPLORATORY') ||
          !/^[a-f0-9]{64}$/.test(result.sha256) || !result.html ||
          (replay && result.sha256 !== data.sha256)) throw Error();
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
