"use strict";
const el=id=>document.getElementById(id);
const value=id=>el(id).value;
const add=(parent,tag,text='')=>{const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;};
const sha=x=>/^[0-9a-f]{64}$/.test(x);
const selected=new Set();
let page=0,items=[],matrix;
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
for(const id of ['top_n','lookback','frequency','fee_bp','digest'])el(id).oninput=clearResult;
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
for(const id of ['all','addMatches','clear'])el(id).onclick=()=>{
  if(id==='clear')selected.clear();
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
    el('period').append(' · '+s.frequency+' · '+(s.top_n?'Top '+s.top_n+' over '+s.lookback+' sessions':'All funds')+' · '+s.fee_bp+' bp');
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
async function send(action){
  clearResult();
  if(action==='qualify')reset();
  const years={start_year:+value('start_year'),end_year:+value('end_year')};
  const req={action};
  if(action==='qualify'){
    if(years.start_year>years.end_year)return note('Choose a valid year range.',true);
    Object.assign(req,years);
  }else if(action==='run'){
    if(!el('top_n').reportValidity()||!el('fee_bp').reportValidity())return;
    if(+value('top_n')>selected.size)return note('Top funds exceeds the selection.',true);
    req.matrix=matrix;
    req.symbols=Array.from(selected).sort();
    req.settings={...years,top_n:+value('top_n'),frequency:value('frequency'),lookback:+value('lookback'),fee_bp:+value('fee_bp')};
  }else{
    req.sha256=value('digest').trim();
    if(!sha(req.sha256))return note('Enter a 64-character result ID.',true);
  }
  el('controls').disabled=true;
  el('busy').hidden=false;
  const start=Date.now();
  const progress=()=>note(({qualify:'Checking histories',run:'Running strategy',replay:'Replaying result'})[action]+' · '+Math.floor((Date.now()-start)/1000)+' s elapsed');
  progress();
  const timer=setInterval(progress,1000);
  el('status').scrollIntoView({block:'nearest'});
  try{
    async function post(body){
      const response=await fetch('/api/archive',{method:'POST',redirect:'error',headers:{
        'Content-Type':'application/json','X-QuantLab-Token':document.querySelector('[name=quantlab-token]').content
      },body:JSON.stringify(body)});
      const result=await response.json();
      if(!response.ok||result.error)throw Error(result.error||'Archive unavailable');
      return result;
    }
    let v=await post(req);
    while(action==='qualify' && v.state==='CHECKING'){
      await new Promise(resolve=>setTimeout(resolve,1500));
      v=await post({action:'status',job:v.job});
    }
    if(action==='qualify'){
      if(v.state!=='READY'||!sha(v.matrix))throw Error('No usable matrix.');
      matrix=v.matrix;
      items=v.instruments.map(x=>{
        const detail=[x.venue,x.state,...x.reasons,...x.warnings].filter(Boolean).join(' · ');
        return {...x,detail,description:(x.code+' '+detail).toUpperCase()};
      });
      el('matrix').textContent=matrix;
      const ready=items.filter(x=>x.state==='READY').length;
      el('ready').textContent=ready;
      el('blocked').textContent=items.length-ready;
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
      el('studio').scrollIntoView();
    }else{
      if(v.state!=='COMPLETE'||!sha(v.sha256)||(action==='replay'&&req.sha256!==v.sha256))throw Error('Invalid result receipt.');
      results(v);
      note(action==='run'?'Backtest complete.':'Replay verified.');
      el('results').scrollIntoView();
    }
  }catch(e){note(e.message,true);el('status').scrollIntoView({block:'nearest'});}
  finally{clearInterval(timer);el('busy').hidden=true;el('controls').disabled=false;}
}
for(const action of ['qualify','run','replay'])el(action).onclick=()=>send(action);
