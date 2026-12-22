"use strict";
const el=id=>document.getElementById(id);
const value=id=>el(id).value;
const add=(parent,tag,text='')=>{const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;};
const sha=x=>/^[0-9a-f]{64}$/.test(x);
const selected=new Set();
let page=0,items=[],matrix,periods=[],paused=false;
const windows=[...document.querySelectorAll('#windows input')];
const rankings=Array.from(el('ranking').options,x=>x.value);
const labelFor=s=>el('ranking').querySelector('option[value="'+(s.ranking||'momentum')+'"]').textContent;
for(const box of windows)box.onchange=reset;
function note(message,error=false){
  el('status').textContent=message;
  el('status').classList.toggle('error',error);
}
function clearResult(){
  el('results').hidden=true;
  note('');
}
function reset(){
  matrix=null;
  periods=[];
  for(const box of windows){
    box.disabled=+value('end_year')-Number(box.value)+1<2011;
    if(box.disabled)box.checked=false;
  }
  selected.clear();
  el('studio').hidden=true;
  items=[];
  clearResult();
}
for(const id of ['start_year','end_year']){
  for(let year=2011;year<=2025;year++)el(id).add(new Option(year,year));
  el(id).value=id==='start_year'?2021:2025;
  el(id).onchange=reset;
}
const defaults={ranking:'momentum',min_dollar_volume:0,top_n:0,lookback:252,sma:0,positive:false,
  max_volatility:0,max_drawdown:0,allocation:'equal',cash_pct:0,cap_pct:100,
  frequency:'quarterly',fee_bp:5,delay:1,benchmark:''};
const preset={...defaults,top_n:20,sma:200,frequency:'monthly',allocation:'inverse_volatility',cap_pct:10,benchmark:'SPY'};
function rules(){
  return Object.fromEntries(Object.entries(defaults).map(([id,v])=>[id,
    typeof v==='boolean'?el(id).checked:typeof v==='number'?+value(id):value(id).trim()]));
}
function describe(s){
  const filters=[];
  if(s.min_dollar_volume)filters.push('minimum daily volume $'+s.min_dollar_volume.toLocaleString('en-US'));
  if(s.sma)filters.push('above '+s.sma+'-session SMA');
  if(s.positive)filters.push('positive momentum');
  if(s.max_volatility)filters.push('annual volatility ≤ '+s.max_volatility+'%');
  if(s.max_drawdown)filters.push('drawdown ≤ '+s.max_drawdown+'%');
  const choice=s.top_n?'Top '+s.top_n+' by '+labelFor(s).toLowerCase():'All passing funds';
  const method=Array.from(el('allocation').options).find(option=>option.value===(s.allocation||'equal')).textContent;
  const lag=s.delay||1;
  return [choice,s.lookback+' sessions',...filters,method,s.cap_pct<100?s.cap_pct+'% cap':'',
    s.cash_pct?s.cash_pct+'% cash reserve':'',s.frequency,lag===1?'next close':lag+' sessions later',
    s.fee_bp+' bp',s.benchmark?'vs '+s.benchmark:''].filter(Boolean).join(' · ');
}
function blocker(s){
  if(selected.size<2||selected.size>10000)return 'Choose 2–10,000 eligible funds.';
  if(s.top_n>selected.size)return 'Top funds exceeds the selection.';
  if(s.benchmark&&!periods[+value('periodChoice')]?.eligible.has(s.benchmark))return 'Choose an eligible benchmark for this period or leave it blank.';
  return '';
}
function refresh(){
  const s=rules(),reason=blocker(s);
  el('ruleSummary').textContent=selected.size.toLocaleString('en-US')+' selected · '+describe(s);
  const minimum=Math.max(s.cash_pct,100-(s.top_n||selected.size)*s.cap_pct);
  el('constraint').textContent=reason||(minimum>s.cash_pct?'The cap leaves at least '+minimum+'% in cash.':'');
  el('run').disabled=el('compare').disabled=Boolean(reason);
}
function apply(values){
  for(const [id,v] of Object.entries(values)){
    if(typeof v==='boolean')el(id).checked=v;
    else el(id).value=v;
  }
  clearResult();refresh();
}
el('preset').onclick=()=>apply(preset);
el('defaults').onclick=()=>apply(defaults);
el('digest').oninput=clearResult;
for(const id of Object.keys(defaults))el(id).oninput=()=>{
  if(id==='benchmark')el(id).value=value(id).toUpperCase();
  clearResult();refresh();
};
const schema='quantlab-etf-universe-v1';
function universeNote(text,error=false){
  el('universeStatus').textContent=text;
  el('universeStatus').classList.toggle('invalid',error);
}
el('saveUniverse').onclick=()=>{
  const name=value('universeName').trim();
  if(!name)return universeNote('Give this selection a name.',true);
  if(selected.size<2||selected.size>10000)return universeNote('Save 2–10,000 eligible funds.',true);
  el('universeJson').value=JSON.stringify({schema,name,symbols:[...selected].sort()});
  universeNote('Prepared '+selected.size+' tickers. Copy the JSON to save it privately.');
};
el('copyUniverse').onclick=async()=>{
  const json=value('universeJson');
  if(!json)return universeNote('Prepare a universe first.',true);
  try{await navigator.clipboard.writeText(json);universeNote('Copied. Save this JSON in a private file.');}
  catch{el('universeJson').select();universeNote('Copy the selected text manually.');}
};
async function listUniverses(key=''){
  const {items,unavailable}=await post({action:'universes'});
  el('savedUniverses').replaceChildren(new Option(items.length?'Choose a list':'No saved lists',''),
    ...items.map(v=>new Option(v.name+' · '+v.count+' funds · '+v.key.slice(0,8),v.key)));
  el('savedUniverses').value=key;
  el('unavailableLists').textContent=unavailable?unavailable+' saved list(s) failed verification. Other lists are available.':'';
}
async function universeAction(work){
  el('controls').disabled=true;
  try{await work();}
  catch(error){universeNote(error.message,true);}
  finally{el('controls').disabled=false;}
}
el('listUniverses').onclick=()=>universeAction(()=>listUniverses());
el('storeUniverse').onclick=()=>universeAction(async()=>{
  const name=value('universeName').trim();
  const {key}=await post({action:'save_universe',matrix,name,symbols:[...selected].sort()});
  await listUniverses(key);
  universeNote('Saved '+name+' in this studio.');
});
el('openUniverse').onclick=()=>universeAction(async()=>{
  const key=value('savedUniverses');
  if(!key)throw Error('Refresh lists and choose a saved universe.');
  const saved=await post({action:'open_universe',key});
  el('universeJson').value=JSON.stringify(saved);
  loadUniverse();
});
el('loadUniverse').onclick=loadUniverse;
function loadUniverse(){
  let saved;
  try{saved=JSON.parse(value('universeJson'));}
  catch{return universeNote('Paste valid universe JSON.',true);}
  if(saved?.schema!==schema||typeof saved.name!=='string'||!saved.name.trim()||saved.name.length>80||
    !Array.isArray(saved.symbols)||saved.symbols.length<2||saved.symbols.length>10000||
    saved.symbols.some(code=>typeof code!=='string')||new Set(saved.symbols).size!==saved.symbols.length){
    return universeNote('Expected a named universe of 2–10,000 unique tickers.',true);
  }
  const eligible=periods[+value('periodChoice')].eligible;
  const missing=saved.symbols.filter(code=>!eligible.has(code));
  if(missing.length)return universeNote(missing.length+' ineligible or absent ticker(s) in this period. Selection unchanged.',true);
  el('universeName').value=saved.name;
  selected.clear();
  for(const code of saved.symbols)selected.add(code);
  el('grade').value=el('evidence').value=el('search').value=el('asset_class').value='';
  el('filter').value='selected';
  clearResult();page=0;render();
  universeNote('Loaded '+selected.size+' tickers for '+saved.name+'.');
};
function matches(){
  const s=value('search').trim().toUpperCase(),filter=value('filter');
  const asset=value("asset_class");
  const grade=value('grade'),evidence=value('evidence');
  const checks={
    identity:x=>['identity_mismatch','ambiguous_identity','reorganization_review'].includes(x.classification_review),
    exposure:x=>x.direction==='inverse'||x.leverage==='amplified',
    hygiene:x=>x.hygiene?.length,actions:x=>x.action_review?.length,
    material:x=>Math.abs(x.impact_bp)>1,mandate:x=>x.mandate_caveat
  };
  return items.filter(x=>(!grade||x.grade===grade)&&
    (!evidence||(checks[evidence]?checks[evidence](x):evidence===x.confidence))&&(!asset||x.asset_class===asset)&&(!filter||(filter==='selected'?selected.has(x.code):x.state===filter))&&x.description.includes(s));
}
function count(){
  el('selected').textContent=selected.size;
  refresh();
}
function render(){
  const rows=matches(),limit=50;
  const eligible=rows.filter(x=>x.state==='READY').length;
  el('useMatches').disabled=eligible<2;
  el('useMatches').textContent='Replace selection with '+eligible+' eligible matches and build';
  page=Math.min(page,Math.max(0,Math.ceil(rows.length/limit)-1));
  const first=page*limit,last=Math.min(rows.length,first+limit);
  el('summary').textContent=rows.length?(first+1)+'–'+last+' of '+rows.length+' matches. Filters preserve your selection.':'No matches';
  el('prev').disabled=!page;
  el('next').disabled=last>=rows.length;
  const list=el('funds');
  list.replaceChildren();
  for(const x of rows.slice(first,last)){
    const label=add(list,'label');
    const box=add(label,'input');
    box.type='checkbox';
    box.disabled=x.state!=='READY';
    box.checked=selected.has(x.code);
    box.onchange=()=>{
      if(box.checked)selected.add(x.code);
      else selected.delete(x.code);
      clearResult();
      if(value('filter')==='selected')render();
      else count();
    };
    const info=add(label,'span');
    add(info,'b',x.code).className='symbol';
    if(x.name)info.append(' · '+x.name);
    add(info,'span',x.detail);
  }
  list.scrollTop=0;
  count();
}
for(const id of ['search','filter','asset_class','grade','evidence'])el(id).oninput=()=>{page=0;render();};
el('useMatches').onclick=()=>{
  const codes=matches().filter(x=>x.state==='READY').map(x=>x.code);
  if(codes.length<2)return;
  selected.clear();
  for(const code of codes)selected.add(code);
  clearResult();page=0;render();
  el('strategy').focus();
};
el('prev').onclick=()=>{page--;render();};
el('next').onclick=()=>{page++;render();};
for(const id of ['all','common','addMatches','clear'])el(id).onclick=()=>{
  if(id==='common'){
    selected.clear();
    for(const code of periods[0].eligible)if(periods.every(p=>p.eligible.has(code)))selected.add(code);
  }else if(id==='clear')selected.clear();
  else for(const x of id==='all'?items:matches())if(x.state==='READY')selected.add(x.code);
  clearResult();page=0;render();
};
const pct=v=>(100*v).toFixed(2)+'%';
const usd=v=>v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
function results(data){
  const labels={strategy:'Strategy',reset:'Reset',hold:'Hold'};
  el('period').textContent=data.days[0]+' – '+data.days.at(-1)+' · '+data.universe_size+' funds · $10,000 initial value';
  const plan=data.plan;
  const w=data.warning_summary;
  el('dataWarnings').textContent=w?
    w.funds+' of '+data.universe_size+' selected ETFs have data warnings.'+
    (w.benchmark?' The benchmark also has warnings.':'')+
    ' Complete-history selection can favor survivors.':'';
  if(plan)el('period').append(' · '+describe(plan.settings));
  if(data.accounts.benchmark)labels.benchmark=plan.settings.benchmark;
  el('accounts').replaceChildren();
  for(const [key,label] of Object.entries(labels)){
    const row=add(el('accounts'),'tr'),a=data.accounts[key];
    add(row,'th',label);
    for(const text of [usd(a.ending_wealth),pct(a.cagr),pct(a.max_drawdown),usd(a.cost),pct(a.turnover)])add(row,'td',text);
  }
  el('archiveDashboard').replaceChildren();
  window.archiveDashboard?.(data,el('archiveDashboard'));
  el('receipt').textContent='Result ID · '+data.sha256;
  if(plan)el('receipt').append(' · Matrix '+plan.matrix+' · '+plan.symbols.join(', '));
  if(data.original_commit)el('receipt').append(' · Created '+data.original_commit.slice(0,8)+' · Verified '+data.verified_commit.slice(0,8));
  el('digest').value=data.sha256;
  el('results').hidden=false;
}
async function post(body){
  const response=await fetch('/api/archive',{method:'POST',redirect:'error',headers:{
    'Content-Type':'application/json','X-QuantLab-Token':document.querySelector('[name=quantlab-token]').content
  },body:JSON.stringify(body)});
  const result=await response.json();
  if(!response.ok||(result.error&&!(body.action==='step'&&result.state==='FAILED')))throw Error(result.error||'Archive unavailable');
  return result;
}
function choosePeriod(){
  clearResult();
  selected.clear();
  const v=periods[+value('periodChoice')];
  matrix=v.matrix;
  items=v.instruments.map(x=>{
    const asset_class=x.asset_class||'Unknown';
    const cash=Number.isFinite(x.impact_bp)?'Cash impact '+x.impact_bp.toFixed(4)+' bp':'';
    const detail=[x.grade&&'Grade '+x.grade,asset_class,x.confidence&&x.confidence+' confidence',
      x.venue,x.state,...x.reasons,...x.warnings,x.product_type,x.direction&&'Direction '+x.direction,
      x.leverage&&'Leverage '+x.leverage,Number.isFinite(x.issuer_target)&&x.issuer_target+'× issuer target at review',
      x.classification_source,x.classification_review?.replaceAll("_"," "),x.mandate_caveat,
      ...(x.hygiene||[]),...(x.action_review||[]),cash].filter(Boolean).join(' · ');
    return {...x,asset_class,detail,description:[x.code,x.name,detail].join(' ').toUpperCase()};
  });
  el('asset_class').replaceChildren(new Option('All classes',''),...[...new Set(items.map(x=>x.asset_class))].sort().map(asset=>new Option(asset,asset)));
  el('benchmarks').replaceChildren(...[...v.eligible].sort().map(code=>new Option(code,code)));
  universeNote('');
  el('matrix').textContent=matrix;
  el('ready').textContent=v.eligible.size;
  el('blocked').textContent=items.length-v.eligible.size;
  const report=v.publication;
  el('publication').hidden=!report;
  if(report){
    const {grades:g,hygiene:h,actions:a,confidence:c}=report;
    el('scope').textContent=[report.policy,'Archive vintage '+(report.vintage||'unknown'),
      report.responses+' archive receipts',report.first+' to '+report.last+' including warm-up',
      report.sessions+' sessions',(v.panel_bytes/1048576).toFixed(2)+' MiB panel and manifest'].join(' · ');
    el('grades').textContent=[(g.C||0)+' exploratory (C)',(g.D||0)+' investigate (D)',
      (g.F||0)+' missing or unsupported (F)',report.warnings+' eligible with warnings',
      (c.unknown||0)+' eligible with unknown exposure'].join(' · ');
    el('coverage').textContent='All '+h.listings+' listings · '+h.flagged+' flagged · '+h.no_rows+
      ' without rows · '+h.leading_gap+' leading gaps · '+h.trailing_gap+' trailing gaps · '+
      h.internal_gap+' internal gaps · '+h.single_gap+' single gaps · '+h.duplicate+' duplicates · '+
      h.invalid_price+' invalid prices · '+h.invalid_volume+' invalid volumes · '+h.stale+' flat runs';
    el('cashAudit').textContent=a.checked+' eligible listings · '+a.empty_splits+' empty split responses · '+
      a.empty_dividends+' empty dividend responses · '+a.backward_only+' fit only backward discounting · '+
      a.gap_over_1bp+' absolute differences over 1 bp. Blocked listings include '+a.contradictions+' conflicts.';
  }
  const groups=v.review.groups;
  el('exclusions').hidden=!groups.length;
  el('causes').replaceChildren(...groups.map(group=>{
    const row=document.createElement('li');
    const examples=group.sample.map(item=>item.code).join(', ');
    row.textContent=group.affected+' · '+group.cause+' ('+examples+')';
    return row;
  }));
  page=0;
  el('grade').value=el('evidence').value=el('search').value=el('filter').value='';
  render();
  el('studio').hidden=false;
  const flagged=items.filter(x=>x.state==='READY'&&x.warnings.length).length;
  note((v.cached?'Verified cached matrix.':'History check complete.')+' '+flagged+' eligible funds have warnings. Review before running.');
}
el('periodChoice').onchange=choosePeriod;
async function qualify(update){
  const end_year=+value('end_year');
  const starts=new Set([+value('start_year'),...windows.filter(x=>x.checked).map(x=>end_year-Number(x.value)+1)]);
  if(+value('start_year')>end_year)throw Error('Choose a valid year range.');
  el('periodChoice').replaceChildren();
  for(const start_year of starts){
    update('Checking '+start_year+'–'+end_year+' · '+(periods.length+1)+' of '+starts.size);
    let v=await post({action:'qualify',start_year,end_year});
    while(v.state==='CHECKING'){
      await new Promise(resolve=>setTimeout(resolve,1500));
      v=await post({action:'status',job:v.job});
    }
    if(v.state!=='READY'||!sha(v.matrix))throw Error('No usable matrix for '+start_year+'–'+end_year+'.');
    const eligible=new Set(v.instruments.filter(x=>x.state==='READY').map(x=>x.code));
    el('periodChoice').add(new Option(start_year+'–'+end_year+' · '+eligible.size+' eligible · '+(v.instruments.length-eligible.size)+' blocked',periods.length));
    periods.push({...v,start_year,end_year,eligible});
  }
  el("common").hidden=periods.length<2;
  choosePeriod();
  el('studio').scrollIntoView();
}
function planFor(period,symbols,ranking){
  const {matrix,start_year,end_year,eligible}=period;
  const missing=symbols.filter(code=>!eligible.has(code));
  if(missing.length)throw Error(start_year+'–'+end_year+' excludes '+missing.length+' selected funds including '+missing.slice(0,5).join(', ')+'. Change selection to compare.');
  const settings={...rules(),start_year,end_year,ranking};
  if(settings.benchmark&&!eligible.has(settings.benchmark))throw Error(start_year+'–'+end_year+' excludes the benchmark '+settings.benchmark+'.');
  return {matrix,symbols,settings};
}
el('pause').onclick=()=>{
  paused=true;
  el('pause').disabled=true;
};
async function compare(plans,update){
  let batch=value('batch').trim(),total;
  if(plans){
    const frozen=await post({action:'freeze',plans});
    if(frozen.total!==plans.length||!sha(frozen.batch))throw Error('Invalid frozen comparison.');
    batch=frozen.batch;
    total=frozen.total;
    el('batch').value=batch;
  }
  if(!sha(batch))throw Error('Enter a 64-character batch ID.');
  el('batchRows').replaceChildren();
  el('batchReceipt').textContent='Batch ID · '+batch;
  el('comparison').hidden=false;
  el('pause').hidden=false;
  el('pause').disabled=false;
  paused=false;
  let failures=0;
  for(let index=0;total===undefined||index<total;index++){
    if(paused)return note('Paused after '+index+' of '+total+'. Resume with the batch ID.');
    update('Checking run '+(index+1)+(total?' of '+total:''));
    const v=await post({action:'step',batch,index});
    total??=v.total;
    if(!Number.isInteger(total)||total<1||total>36||v.batch!==batch||v.index!==index||v.total!==total||!['FAILED','COMPLETE'].includes(v.state))throw Error('Invalid batch receipt.');
    const s=v.settings;
    const row=add(el('batchRows'),'li',s.start_year+'–'+s.end_year+' · '+labelFor(s)+' · ');
    if(v.state==='FAILED'){
      failures++;
      row.append('Failed · '+(v.error||'Unavailable'));
    }else{
      if(!sha(v.sha256))throw Error('Invalid batch result ID.');
      const a=v.accounts.strategy;
      row.append('$'+usd(a.ending_wealth)+' · CAGR '+pct(a.cagr)+' · Max loss '+pct(a.max_drawdown)+' · Result ID '+v.sha256);
    }
  }
  note(total+' runs checked · '+failures+' failed.',failures>0);
}
async function send(action){
  clearResult();
  if(action==='qualify')reset();
  const req={action};
  let plans;
  if(action==='run'||action==='compare'){
    if(!Object.keys(defaults).every(id=>el(id).reportValidity()))return;
    const reason=blocker(rules());
    if(reason)return note(reason,true);
    const symbols=Array.from(selected).sort();
    if(action==='compare'){
      if(!+value('top_n'))return note('Choose a positive top fund count to compare rankings.',true);
      try{plans=periods.flatMap(p=>rankings.map(r=>planFor(p,symbols,r)));}
      catch(e){return note(e.message,true);}
    }else Object.assign(req,planFor(periods[+value('periodChoice')],symbols,value('ranking')));
  }else if(action==='replay'){
    req.sha256=value('digest').trim();
    if(!sha(req.sha256))return note('Enter a 64-character result ID.',true);
  }
  el('controls').disabled=true;
  el('busy').hidden=false;
  const start=Date.now();
  let message=({qualify:'Checking histories',run:'Running strategy',replay:'Replaying result',compare:'Freezing comparison',resume:'Resuming comparison'})[action];
  const progress=()=>note(message+' · '+Math.floor((Date.now()-start)/1000)+' s elapsed');
  const update=text=>{message=text;progress();};
  progress();
  const timer=setInterval(progress,1000);
  el('status').scrollIntoView({block:'nearest'});
  try{
    if(action==='qualify')await qualify(update);
    else if(action==='compare'||action==='resume')await compare(plans,update);
    else{
      const v=await post(req);
      if(v.state!=='COMPLETE'||!sha(v.sha256)||(action==='replay'&&req.sha256!==v.sha256))throw Error('Invalid result receipt.');
      results(v);
      note(action==='run'?'Backtest complete.':'Replay verified.');
      el('results').scrollIntoView();
    }
  }catch(e){note(e.message,true);el('status').scrollIntoView({block:'nearest'});}
  finally{el('pause').hidden=true;clearInterval(timer);el('busy').hidden=true;el('controls').disabled=false;}
}
for(const action of ['qualify','run','replay','compare','resume'])el(action).onclick=()=>send(action);
