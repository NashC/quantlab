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
for(const id of ['ranking','min_dollar_volume','top_n','lookback','frequency','fee_bp','digest'])el(id).oninput=clearResult;
function matches(){
  const s=value('search').trim().toUpperCase(),filter=value('filter');
  return items.filter(x=>(!filter||(filter==='selected'?selected.has(x.code):x.state===filter))&&x.description.includes(s));
}
function count(){
  el('selected').textContent=selected.size;
  el('run').disabled=selected.size<2||selected.size>10000;
}
function render(){
  const rows=matches(),limit=50;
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
    add(info,'b',x.code);
    info.append(' · '+x.detail);
  }
  list.scrollTop=0;
  count();
}
for(const id of ['search','filter'])el(id).oninput=()=>{page=0;render();};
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
  if(plan){
    const s=plan.settings;
    el('period').append(' · '+s.frequency+' · '+(s.top_n?labelFor(s)+' · Top '+s.top_n+' over '+s.lookback+' sessions':'All funds')+' · '+s.fee_bp+' bp · Minimum volume $'+(s.min_dollar_volume||0).toLocaleString('en-US'));
  }
  el('accounts').replaceChildren();
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 600 220');
  svg.setAttribute('role','img');
  svg.setAttribute('aria-label','Wealth in USD at each trading close');
  const values=Object.values(data.wealth).flat();
  const low=Math.min(...values),high=Math.max(...values);
  for(const [i,key] of Object.keys(labels).entries()){
    const color=['var(--a)','var(--b)','var(--dim)'][i];
    const row=add(el('accounts'),'tr'),a=data.accounts[key];
    add(row,'th',labels[key]).style.color=color;
    for(const text of [usd(a.ending_wealth),pct(a.cagr),pct(a.max_drawdown),usd(a.cost),pct(a.turnover)])add(row,'td',text);
    const line=document.createElementNS(svg.namespaceURI,'polyline');
    line.setAttribute('points',data.wealth[key].map((v,j)=>[140+454*j/(data.days.length-1),190-160*(v-low)/(high-low||1)]).join(' '));
    line.setAttribute('fill','none');
    line.setAttribute('stroke',color);
    line.setAttribute('stroke-width',3);
    if(i)line.setAttribute('stroke-dasharray',i===1?'9 6':'2 4');
    svg.append(line);
  }
  for(const [price,y] of [[low,196],[high,36]]){
    const axis=document.createElementNS(svg.namespaceURI,'text');
    axis.setAttribute('y',y);axis.setAttribute('fill','currentColor');axis.setAttribute('font-size',20);
    axis.textContent='$'+Math.round(price).toLocaleString('en-US');svg.append(axis);
  }
  el('plot').replaceChildren(svg);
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
    const detail=[x.venue,x.state,...x.reasons,...x.warnings].filter(Boolean).join(' · ');
    return {...x,detail,description:(x.code+' '+detail).toUpperCase()};
  });
  el('matrix').textContent=matrix;
  el('ready').textContent=v.eligible.size;
  el('blocked').textContent=items.length-v.eligible.size;
  const groups=v.review.groups;
  el('exclusions').hidden=!groups.length;
  el('causes').replaceChildren(...groups.map(group=>{
    const row=document.createElement('li');
    const examples=group.sample.map(item=>item.code).join(', ');
    row.textContent=group.affected+' · '+group.cause+' ('+examples+')';
    return row;
  }));
  page=0;
  el('search').value=el('filter').value='';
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
  return {matrix,symbols,settings:{start_year,end_year,ranking,min_dollar_volume:+value('min_dollar_volume'),
    top_n:+value('top_n'),frequency:value('frequency'),lookback:+value('lookback'),fee_bp:+value('fee_bp')}};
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
    if(!['top_n','fee_bp','min_dollar_volume'].every(id=>el(id).reportValidity()))return;
    if(+value('top_n')>selected.size)return note('Top funds exceeds the selection.',true);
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
