'use strict';
const el = id => document.getElementById(id);
const form = document.querySelector('form');
const names = id => el(id).value.trim().toUpperCase().split(/[,\s]+/).filter(Boolean).sort();
function settings() {
  const defense=el('defense').value;
  return {schema:1, defense,...(defense==='volatility'?{target_pct:el('target_pct').valueAsNumber}:{}), allocation:el('allocation').value, start_year:el("start_year").valueAsNumber, end_year:el("end_year").valueAsNumber, symbols:names('symbols'), equities:names('equities'), frequency:el('frequency').value,
    lookback:Number(el('lookback').value), top_n:el('selection').value==='all'?names('symbols').length:el('top_n').valueAsNumber,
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
  el('analysis').hidden=true;
  el('analyze').disabled=true;
  check = null;
  el('run').disabled = true;
  el('report').hidden = true;
  el('report').removeAttribute('srcdoc');
  el('status').textContent = '';
}
form.oninput = () => {
  el('target_pct').disabled=el('defense').value!=='volatility';
  el('top_n').disabled=el('selection').value==='all';
  invalidate();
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
  if(replay && !/^[a-f0-9]{64}$/.test(el('digest').value.trim())){
    el('status').textContent='Enter a 64-character result ID.';
    return;
  }
  if (!(replay ? el('digest') : form).reportValidity()) return;
  const data = replay ? {action, sha256:el('digest').value.trim()} : {action, spec:settings(), batch:el('mode').value === 'batch'};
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
      el('analyze').disabled=result.portfolio_analysis!==true;
      el('status').textContent += ' Report SHA-256 · ' + result.report_sha256;
    }
  } catch {
    if (current === version) el('status').textContent = 'Studio unavailable. Check your local server.';
  } finally {
    el('check').disabled = el('replay').disabled = false;
  }
}
for (const action of ['check','run','replay']) el(action).onclick = () => send(action);

let preview=null, generation=0, paused=false;
function invalidate() {
  generation++;
  preview=null;
  el('freeze').disabled=true;
  el('plan').textContent=(el('mode').value==='batch'?'Fixed six-case batch':label(settings()))+' · '+settings().fee_bp+' bp per dollar traded';
}
function label(s) {
  return [s.top_n===s.symbols.length?'All '+s.top_n+' funds':'Top '+s.top_n+' of '+s.symbols.length,
    s.allocation.replaceAll('_',' '),s.lookback+' sessions',s.frequency,
    s.defense==='volatility'?s.target_pct+'% target':s.defense==='trend'?'Trend':'No overlay'].join(' · ');
}
function axes(s) {
  return {top_n:el('varySelection').checked?[s.top_n,s.symbols.length]:[s.top_n],
    allocation:el('varySizing').checked?['equal','inverse_volatility','risk_parity','minimum_variance']:[s.allocation],
    defense:el('varyDefense').checked?['none','trend','volatility']:[s.defense],
    frequency:el('varyTiming').checked?['monthly','quarterly']:[s.frequency],
    lookback:el('varyWindow').checked?[63,126,252]:[s.lookback]};
}
function add(parent,tag,text) {
  const node=document.createElement(tag);
  node.textContent=text;
  parent.append(node);
  return node;
}
async function portfolio(request) {
  const res=await fetch('/api/portfolio',{method:'POST',redirect:'error',headers:{
    'Content-Type':'application/json','X-QuantLab-Token':document.querySelector('[name=quantlab-token]').content
  },body:JSON.stringify(request)});
  const result=await res.json();
  if(!res.ok || result.state==='BLOCKED')throw Error(result.message||result.error||'Review settings');
  return result;
}
const pct=x=>(100*Number(x)).toFixed(2)+'%';
function trial(row, paths) {
  if(!row.index){
    const s=row.spec;
    add(el('cases'),'p',s.symbols.join(', ')+' · '+s.start_year+'–'+s.end_year+
      ' · '+s.fee_bp+' bp · '+s.equity_cap_pct+'% equity cap on '+(s.equities.join(', ')||'no funds'));
  }
  const card=add(el('cases'),'article','');
  add(card,'strong',(row.index+1)+'. '+label(row.spec));
  if(row.state==='FAILED'){add(card,'p','Failed · '+row.reason);return;}
  for(const [key,title] of [['strategy','Portfolio'],['monthly','Reset'],['benchmark','Hold']]){
    const m=row.metrics[key];
    add(card,'p',title+' · CAGR '+pct(m.cagr)+' · Maximum loss '+pct(m.max_drawdown)+' · Costs $'+Number(m.cost_usd).toFixed(2));
  }
  if(row.path_id){
    if(paths.has(row.path_id))add(card,'p','Same daily wealth as trial '+paths.get(row.path_id)+'.');
    else paths.set(row.path_id,row.index+1);
  }
  if(row.statistics){
    if(row.statistics.matches_reset)add(card,'p','Daily net returns match the reset control.');
    const st=row.statistics;
    add(card,'p','Mean excess vs reset '+pct(st.annual_mean)+' · Adjusted interval '+pct(st.low)+' to '+pct(st.high));
  }
  const btn=add(card,'button','Replay this trial');
  btn.onclick=()=>{
    el('digest').value=row.sha256;
    send('replay');
    el('status').scrollIntoView();
  };
}
async function sweep(action){
  if(action==='resume')preview=null;
  clearWalk();
  el('walk').disabled=true;
  const ticket=generation;
  const status=el('progress');
  const paths=new Map();
  let count=0, failed=0;
  paused=false;
  for(const id of ['preview','freeze','resume','grid'])el(id).disabled=true;
  status.textContent='Checking saved inputs…';
  el('cases').replaceChildren();
  try{
    if(action==='preview'){
      preview=null;
      if(!form.reportValidity())throw Error('Check the portfolio settings.');
      if(el('mode').value==='batch')throw Error('Choose One setting above to define the starting portfolio for a custom sweep.');
      const spec=settings();
      if(el('varySelection').checked && spec.top_n>=spec.symbols.length)
        throw Error('Choose a ranked subset smaller than the universe to compare with all funds.');
      const data={spec,axes:axes(spec)};
      const v=await portfolio({action,...data});
      if(ticket!==generation)throw Error('Settings changed. Preview again.');
      preview={...data,check:v.check};
      status.textContent=v.variants.length+' trials · '+(v.distinct??v.variants.length)+
        ' distinct rule settings · Source '+v.source;
      if(v.distinct<v.variants.length)add(el('cases'),'p','Some settings repeat the same rule. Equal weights across all funds ignore the lookback. Selecting one fund makes sizing irrelevant.');
      for(const s of v.variants)add(el('cases'),'p',label(s));
      if(v.distinct===1)preview=null;
      return;
    }
    if(action==='freeze'){
      if(!preview)throw Error('Preview the sweep first.');
      const v=await portfolio({action,...preview});
      if(ticket!==generation){
        el('grid').value=v.grid;
        throw Error('Settings changed during freeze. Review the frozen sweep before resuming.');
      }
      el('grid').value=v.grid;
      preview=null;
    }
    const grid=el('grid').value.trim();
    if(!/^[a-f0-9]{64}$/.test(grid))throw Error('Enter the saved sweep ID.');
    el('pause').disabled=false;
    let total=1;
    while(count<total && !paused){
      status.textContent='Checking trial '+(count+1)+' · Save the sweep ID to resume.';
      const row=await portfolio({action:'step',grid,index:count});
      total=row.total;
      trial(row,paths);
      if(row.state==='FAILED')failed++;
      count++;
    }
    status.textContent=(count===total?'Finished':'Paused')+' · '+count+' of '+total+' reviewed · '+failed+' failed · '+paths.size+' distinct portfolio paths. Results use the frozen settings.';
  }catch(e){status.textContent=e.message;}
  finally{
    for(const id of ['preview','resume','grid'])el(id).disabled=false;
    el('freeze').disabled=!preview;
    el('pause').disabled=true;
    el('walk').disabled=false;
  }
}
for(const id of ['preview','freeze','resume'])el(id).onclick=()=>sweep(id);
el('axes').oninput=invalidate;
el('pause').onclick=()=>{paused=true;};
el('analyze').onclick=async()=>{
  const ticket=version;
  el('analyze').disabled=true;
  el('analysis').hidden=true;
  el('status').textContent='Replaying the saved ledger…';
  try{
    const v=await portfolio({action:'analyze',sha256:el('digest').value});
    if(ticket!==version)return;
    el('attribution').srcdoc=v.html;
    el('analysis').hidden=false;
    const f=v.frontier;
    el('points').replaceChildren();
    el('training').textContent=f.points.length?
      'All eligible funds · '+f.start+' to '+f.through+' · '+f.observations+
      ' returns before entry. Annualized gross arithmetic estimates with 20% covariance shrinkage. First row minimizes estimated variance. These are training estimates only.':
      'No feasible frontier verified for this window.';
    if(f.points.length){
      const table=add(el('points'),'table','');
      const header=add(table,'tr','');
      const funds=[...v.symbols,'BIL'];
      for(const h of ['Volatility','Mean return',...funds])add(header,'th',h);
      for(const point of f.points){
        const tr=add(table,'tr','');
        for(const x of [point.volatility,point.expected_return,...funds.map(s=>point.weights[s])])add(tr,'td',pct(x));
      }
    }
    el('status').textContent='Verified portfolio attribution · Entry '+v.entry;
    el('analysis').scrollIntoView();
  }catch(e){if(ticket===version)el('status').textContent=e.message;}
  finally{if(ticket===version)el('analyze').disabled=false;}
};
invalidate();
function clearWalk(){
  el('walk-report').hidden=true;
  el('walk-report').removeAttribute('srcdoc');
  el('walk-status').textContent='';
}
el('grid').oninput=clearWalk;
el('walk').onclick=async()=>{
  clearWalk();
  const grid=el('grid').value.trim();
  const status=el('walk-status');
  if(!/^[a-f0-9]{64}$/.test(grid)){
    status.textContent='Enter the saved sweep ID first.';
    return;
  }
  for(const id of ['walk','grid','preview','resume','freeze'])el(id).disabled=true;
  status.textContent='Verifying the frozen sweep and replaying each account…';
  try{
    const result=await portfolio({action:'walk',grid});
    if(result.state!=='HISTORICAL'||!result.html)throw Error('Missing historical report.');
    el('walk-report').srcdoc=result.html;
    el('walk-report').hidden=false;
    status.textContent='Historical evaluation · '+result.sha256;
  }catch(e){status.textContent=e.message;}
  finally{
    for(const id of ['walk','grid','preview','resume'])el(id).disabled=false;
    el('freeze').disabled=!preview;
  }
};
