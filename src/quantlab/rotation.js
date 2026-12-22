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
  clearDrift();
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
    add(card,'p','Mean excess vs reset '+pct(st.annual_mean)+(st.raw_p===null?' · No usable variance for an interval':' · Adjusted interval '+pct(st.low)+' to '+pct(st.high)));
  }
  const btn=add(card,'button','Replay this trial');
  btn.onclick=()=>{
    el('digest').value=row.sha256;
    send('replay');
    el('status').scrollIntoView();
  };
}
let jobGrid, jobRun, timer, jobTicket=0;
async function job(action){
  clearTimeout(timer);
  const ticket=++jobTicket;
  const state=el('jobState'), bar=el('jobBar');
  el('stopJob').disabled=el('background').disabled=true;
  try{
    const req={action};
    if(action==='job-start'){
      req.grid=el('grid').value.trim();
      if(!/^[a-f0-9]{64}$/.test(req.grid))throw Error('Enter the saved sweep ID first.');
    }
    if(action==='job-pause')Object.assign(req,{grid:jobGrid,run:jobRun});
    const v=await portfolio(req);
    if(ticket!==jobTicket)return;
    jobGrid=v.grid;
    jobRun=v.run;
    const active=['RUNNING','PAUSING'].includes(v.state);
    bar.hidden=!jobGrid;
    if(jobGrid){
      bar.max=v.total;
      bar.value=v.reviewed;
      if(!el('grid').value && !el('grid').disabled)el('grid').value=jobGrid;
    }
    state.textContent=jobGrid?[v.state,v.reviewed+' of '+v.total+' reviewed',v.failed+' failed',
      v.message,jobGrid,v.state==='FINISHED'?'Open the saved sweep to inspect trials.':''].filter(Boolean).join(' · '):'No sweep in this server session.';
    el('stopJob').disabled=v.state!=='RUNNING';
    el('background').disabled=active;
    if(active)timer=setTimeout(()=>job('job-status'),1500);
  }catch(e){
    if(ticket!==jobTicket)return;
    state.textContent=e.message;
    bar.hidden=true;
    el('background').disabled=false;
  }
}
el('background').onclick=()=>job('job-start');
el('monitor').onclick=()=>job('job-status');
el('stopJob').onclick=()=>job('job-pause');
async function sweep(action){
  if(action==='resume')preview=null;
  clearWalk();
  for(const id of ['walk','windows','family'])el(id).disabled=true;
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
    if(action==='freeze' && el('useJob').checked){
      status.textContent='Frozen. See background sweep progress below.';
      await job('job-start');
      return;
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
    for(const id of ['walk','windows','family'])el(id).disabled=false;
  }
}
for(const id of ['preview','freeze','resume'])el(id).onclick=()=>sweep(id);
el('axes').oninput=invalidate;
el('pause').onclick=()=>{paused=true;};
function clearDrift(){
  el('drift').replaceChildren();
  el('drift').hidden=true;
}
window.addEventListener('pagehide',clearDrift);
function showDrift(data,symbols){
  clearDrift();
  if(!data)return;
  const panel=el('drift'),funds=[...symbols,'BIL'];
  const weights=funds.map(s=>Number(data.weights[s]));
  if(!weights.every((w,i)=>typeof data.weights[funds[i]]==='string' && data.weights[funds[i]].trim() && w>=0 && w<=1) ||
     Math.abs(weights.reduce((a,b)=>a+b,0)-1)>1e-9)return;
  add(panel,'h2','Private holdings comparison');
  add(panel,'p','Compare market values in USD with the historical strategy at the close on '+data.as_of+
    '. Include cash and funds outside this portfolio under Other. Blank means zero. Entries stay in this tab and are never submitted or saved.');
  const fields=add(panel,'div','');
  fields.className='amounts';
  funds.push('Other');
  weights.push(0);
  const inputs=funds.map(s=>{
    const field=add(add(fields,'label',s+' (USD)'),'input','');
    field.inputMode='decimal';
    field.autocomplete='off';
    field.spellcheck=false;
    field.oninput=update;
    return field;
  });
  const clear=add(add(panel,'div',''),'button','Clear holdings');
  clear.parentElement.className='actions';
  clear.onclick=()=>{for(const input of inputs)input.value=''; update();};
  const note=add(panel,'p','');
  note.setAttribute('role','status');
  const output=add(panel,'div','');
  output.style.overflow='auto';
  function update(){
    output.replaceChildren();
    const amounts=inputs.map(input=>{
      const raw=input.value.trim();
      const valid=!raw || /^\d{1,12}(?:\.\d{1,2})?$/.test(raw);
      input.setAttribute('aria-invalid',String(!valid));
      if(!valid)return NaN;
      const [whole,cents='']=raw.split('.');
      return Number(whole)*100+Number(cents.padEnd(2,'0'));
    });
    const total=amounts.reduce((a,b)=>a+b,0);
    if(!total){
      note.textContent=Number.isNaN(total)?'Enter nonnegative USD amounts with up to 12 digits and two decimal places. Omit commas.':'Enter a positive amount to compare holdings.';
      return;
    }
    const gaps=amounts.map((amount,i)=>amount/total-weights[i]);
    note.textContent='Allocation drift · '+pct(gaps.reduce((a,b)=>a+Math.abs(b),0)/2)+
      ' of total value · '+(total/100).toLocaleString('en-US',{style:'currency',currency:'USD'})+
      ' entered. The gap is your weight minus the historical weight in percentage points.';
    const table=add(output,'table','');
    const head=add(table,'tr','');
    for(const title of ['Fund','Yours','Historical','Gap (pp)'])add(head,'th',title);
    funds.forEach((s,i)=>{
      const tr=add(table,'tr','');
      add(tr,'th',s);
      for(const value of [pct(amounts[i]/total),pct(weights[i]),(gaps[i]*100).toFixed(2)])add(tr,'td',value);
    });
    const shocks=Object.entries(data.shocks_pct||{});
    const covered=funds.slice(0,-1);
    if(!shocks.length || !shocks.every(([,moves])=>moves &&
       covered.every(s=>Number.isFinite(moves[s]) && moves[s]>=-100))){
      add(output,'p','Stress estimates unavailable. A complete set of shocks is required.');
      return;
    }
    add(output,'h3','Hypothetical stress comparison');
    add(output,'p','Uses the same simultaneous shocks as Portfolio stress. No trades or costs. Gap equals your change minus the historical strategy change.');
    const other=amounts.at(-1);
    add(output,'p','Shock coverage · '+pct((total-other)/total)+' of entered value.');
    if(other)add(output,'p','Other is uncovered ('+pct(other/total)+'). USD change covers named funds only. Your total return and gap are unknown.');
    const stress=add(output,'table','');
    const header=add(stress,'tr','');
    for(const text of ['Scenario','Your covered USD change','Yours','Historical','Gap (pp)'])add(header,'th',text);
    for(const [scenario,moves] of shocks){
      const delta=covered.reduce((v,s,i)=>v+amounts[i]*moves[s]/100,0);
      const saved=covered.reduce((v,s,i)=>v+weights[i]*moves[s]/100,0);
      const line=add(stress,'tr','');
      add(line,'th',scenario);
      add(line,'td',other===total?'—':(delta/100).toLocaleString('en-US',{style:'currency',currency:'USD'}));
      add(line,'td',other?'—':pct(delta/total));
      add(line,'td',pct(saved));
      add(line,'td',other?'—':((delta/total-saved)*100).toFixed(2));
    }
  }
  panel.hidden=false;
  update();
}
function frontierView(points,funds){
  const box=add(el('points'),'article','');
  box.id='frontier';
  const chart=document.createElementNS('http://www.w3.org/2000/svg','svg');
  box.append(chart);
  chart.setAttribute('viewBox','0 0 360 212');
  chart.setAttribute('role','img');
  chart.setAttribute('aria-label','Training estimates of annual mean return against volatility. Select portfolios below.');
  function draw(tag,attrs,text=''){
    const node=document.createElementNS(chart.namespaceURI,tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    node.textContent=text;
    chart.append(node);
    return node;
  }
  function label(x,y,value,anchor='middle'){
    draw('text',{x,y,fill:'currentColor','font-size':14,'text-anchor':anchor},value);
  }
  const lo=points[0],hi=points.at(-1);
  const scale=(x,a,b)=>a===b ? 0.5 : (x-a)/(b-a);
  const xy=points.map(p=>[84+226*scale(p.volatility,lo.volatility,hi.volatility),
                           158-118*scale(p.expected_return,lo.expected_return,hi.expected_return)]);
  label(8,18,'Mean return','start');
  label(196,208,'Volatility');
  for(const i of new Set([0,points.length-1])){
    const [x,y]=xy[i];
    draw('path',{d:'M78 '+y+'H318 M'+x+' 34V165',stroke:'var(--edge)',fill:'none','stroke-dasharray':'3 3'});
    label(72,y+5,pct(points[i].expected_return),'end');
    label(x,182,pct(points[i].volatility));
  }
  draw('polyline',{points:xy.join(' '),stroke:'var(--a)','stroke-width':2,fill:'none'});
  const selectors=add(box,'div','');
  function picker(title,index){
    const select=add(add(selectors,'label',title),'select','');
    points.forEach((p,i)=>select.add(new Option((i+1)+' · '+pct(p.volatility)+' volatility',i)));
    select.selectedIndex=index;
    select.onchange=update;
    return select;
  }
  const a=picker('A · Select on chart or here',0);
  const b=picker('B · Compare against',points.length-1);
  const note=add(box,'p','');
  note.setAttribute('aria-live','polite');
  const table=add(box,'table','');
  const dots=xy.map(([cx,cy],i)=>{
    const dot=draw('circle',{cx,cy,stroke:'var(--paper)','stroke-width':2});
    dot.onclick=()=>{a.selectedIndex=i; update();};
    return dot;
  });
  function update(){
    dots.forEach((dot,i)=>{
      dot.setAttribute('r',i===a.selectedIndex?9:6);
      dot.setAttribute('fill',i===a.selectedIndex?'var(--a)':i===b.selectedIndex?'var(--b)':'var(--dim)');
    });
    const first=points[a.selectedIndex],second=points[b.selectedIndex];
    const shift=funds.reduce((n,s)=>n+Math.abs(first.weights[s]-second.weights[s]),0)/2;
    note.textContent='Moving from B to A reallocates '+pct(shift)+' of capital. Purchases plus sales total '+pct(2*shift)+' before costs.';
    table.replaceChildren();
    function line(tag,values){
      const row=add(table,'tr','');
      for(const value of values)add(row,tag,value);
    }
    line('th',['Estimate','A','B','A − B (pp)']);
    const metric=(title,x,y)=>line('td',[title,pct(x),pct(y),(100*(x-y)).toFixed(2)]);
    metric('Volatility',first.volatility,second.volatility);
    metric('Mean return',first.expected_return,second.expected_return);
    for(const name of funds)metric(name,first.weights[name],second.weights[name]);
  }
  update();
}
const comparisons=['robust','benchmark','history','joint','horizons'];
function busyComparison(value){
  for(const id of comparisons)el(id).disabled=value;
  for(const input of el('benchWeights').querySelectorAll('input'))input.disabled=value;
}
function setupBenchmark(v){
  el('custom').open=false;
  el('benchWeights').replaceChildren();
  el('benchHint').textContent='Use percentages totaling 100. Saved equity cap '+v.cap+'% applies to '+(v.equities?.join(', ')||'no funds')+'. These are study weights, separate from private holdings.';
  for(const symbol of [...v.symbols,'BIL']){
    const input=add(add(el('benchWeights'),'label',symbol+' (%)'),'input','');
    input.dataset.symbol=symbol;
    input.inputMode='decimal';
    input.autocomplete='off';
    input.placeholder='0';
    input.oninput=()=>{el('robustReport').hidden=true;el('robustStatus').textContent='';};
  }
}
for(const id of comparisons)el(id).onclick=async()=>{
  const ticket=version, sha256=el('digest').value;
  const report=el('robustReport'), status=el('robustStatus');
  busyComparison(true);
  report.hidden=true;
  status.textContent=id==='history'?'Checking pinned history…':'Replaying the saved portfolio…';
  try{
    const req={action:id==='robust'?'robustness':id,sha256};
    if(id==='benchmark'){
      req.weights={};
      for(const input of el('benchWeights').querySelectorAll('input')){
        const raw=input.value.trim()||'0';
        if(!/^\d{1,3}(?:\.\d{1,2})?$/.test(raw))throw Error('Use nonnegative percentages with up to two decimal places.');
        req.weights[input.dataset.symbol]=Math.round(Number(raw)*100);
      }
      if(Object.values(req.weights).reduce((a,b)=>a+b,0)!==10000)throw Error('Weights must total 100%.');
    }
    const v=await portfolio(req);
    if(ticket!==version)return;
    if(v.sha256!==sha256 || !v.html)throw Error('Unexpected result.');
    // Replace the browsing context so a previous result cannot flash during navigation.
    const next=report.cloneNode(false);
    next.srcdoc=v.html;
    next.hidden=false;
    report.replaceWith(next);
    status.textContent=id==='history'?'Pinned data check only.':'Verified against the saved ledger.';
  }catch(e){if(ticket===version)status.textContent=e.message;}
  finally{if(ticket===version)busyComparison(false);}
};
el('analyze').onclick=async()=>{
  version++;
  busyComparison(false);
  el('robustReport').hidden=true;
  el('robustStatus').textContent='';
  const ticket=version;
  clearDrift();
  el('analyze').disabled=true;
  el('analysis').hidden=true;
  el('status').textContent='Replaying the saved ledger…';
  try{
    const v=await portfolio({action:'analyze',sha256:el('digest').value});
    if(ticket!==version)return;
    el('stress').hidden=!v.stress;
    el('stress').srcdoc=v.stress||'';
    el('attribution').srcdoc=v.html;
    el('analysis').hidden=false;
    setupBenchmark(v);
    showDrift(v.holdings,v.symbols);
    const f=v.frontier;
    el('points').replaceChildren();
    el('training').textContent=f.points.length?
      'All eligible funds · '+f.start+' to '+f.through+' · '+f.observations+
      ' returns before entry. Annualized gross arithmetic estimates with 20% covariance shrinkage. Portfolio 1 minimizes estimated variance. These are training estimates only.':
      'No feasible frontier verified for this window.';
    if(f.points.length){
      const funds=[...v.symbols,'BIL'];
      frontierView(f.points,funds);
      const table=add(el('points'),'table','');
      const header=add(table,'tr','');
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
for(const action of ['walk','windows','family'])el(action).onclick=async()=>{
  clearWalk();
  const grid=el('grid').value.trim();
  const status=el('walk-status');
  if(!/^[a-f0-9]{64}$/.test(grid)){
    status.textContent='Enter the saved sweep ID first.';
    return;
  }
  for(const id of ['walk','windows','family','grid','preview','resume','freeze'])el(id).disabled=true;
  status.textContent='Verifying the frozen sweep and replaying each account…';
  try{
    const result=await portfolio({action,grid});
    if(action!=='walk'){
      if(result.state!=='REVIEW'||result.grid!==grid||!result.html)throw Error('Missing sweep review.');
      el('walk-report').srcdoc=result.html;
      el('walk-report').hidden=false;
      status.textContent='Exploratory review · Report SHA-256 '+result.report_sha256;
      return;
    }
    if(result.state!=='HISTORICAL'||!result.html)throw Error('Missing historical report.');
    el('walk-report').srcdoc=result.html;
    el('walk-report').hidden=false;
    status.textContent='Historical evaluation · '+result.sha256;
  }catch(e){status.textContent=e.message;}
  finally{
    for(const id of ['walk','windows','family','grid','preview','resume'])el(id).disabled=false;
    el('freeze').disabled=!preview;
  }
};
