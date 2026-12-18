"use strict";
(() => {
  const get = id => document.getElementById(id);
  const data = JSON.parse(get('payload').textContent);
  const pct = v => (100*Number(v)).toFixed(2)+'%';
  const accounts = () => data.cases[get('cost').selectedIndex].accounts;
  function targets() {
    const d = data.decisions[Number(get('month').value)];
    const method = get('method').value;
    get('dates').textContent = 'Fill '+d.fill_date+' · Returns from '+d.start+' through '+d.signal_date;
    const rows = get('targets');
    rows.replaceChildren();
    for (const key of Object.keys(d.weights[method]).sort()) {
      const tr = document.createElement('tr');
      for (const value of [key, data.names[key], pct(d.weights[method][key]),
                           key==='BIL' ? 'Reserve' : pct(d.risk_shares[method][key])]) {
        const e = document.createElement(tr.children.length ? 'td' : 'th');
        e.textContent = value;
        if (e.tagName==='TH') e.scope='row';
        tr.append(e);
      }
      rows.append(tr);
    }
    get('month').setAttribute('aria-valuetext',d.fill_date);
  }
  function point() {
    const i = Number(get('period').value), a = accounts();
    const r = a[get('method').value].rolling[i], b = a[get('control').value].rolling[i];
    const x = 14 + i * 972 / (a.equal.rolling.length-1);
    get('cursor').setAttribute('x1',x);
    get('cursor').setAttribute('x2',x);
    get('period').setAttribute('aria-valuetext',r.through);
    get('reading').textContent = r.through+' · '+pct(r.total_return)+' vs '+pct(b.total_return);
  }
  function chart() {
    const a = accounts(), paths = [a[get('method').value].rolling, a[get('control').value].rolling];
    const values = paths.flatMap(p=>p.map(r=>Number(r.total_return)));
    const low = Math.min(0,...values), high = Math.max(0,...values);
    const y = v=> 234 - (v-low)*218/(high-low || 1);
    paths.forEach((series,j)=>{
      get('line'+j).setAttribute('points',series.map((r,i)=>
        (14+i*972/(series.length-1)).toFixed(2)+','+y(Number(r.total_return)).toFixed(2)).join(' '));
    });
    get('zero').setAttribute('y1',y(0));
    get('zero').setAttribute('y2',y(0));
    get('range').textContent = 'Scale '+pct(low)+' to '+pct(high)+' · Dashed line at zero';
    get('legendA').textContent = get('method').selectedOptions[0].textContent;
    get('legendB').textContent = get('control').selectedOptions[0].textContent;
    document.querySelectorAll('[data-cost]').forEach(section=>{
      section.hidden = section.dataset.cost !== get('cost').value;
    });
    point();
    targets();
  }
  for(const id of ['cost','control','method']) get(id).addEventListener('change',chart);
  get('period').addEventListener('input',point);
  get('month').addEventListener('input',targets);
  chart();
})();