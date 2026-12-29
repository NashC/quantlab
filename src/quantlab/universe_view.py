"""Offline historical ETF universe explorer."""


def render() -> str:
    return r"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>US ETF universe · QuantLab</title>
<style>
*{box-sizing:border-box}
:root{--ink:#112f35;--mute:#526c73;--line:#dfE8e8;--teal:#00796b;--wash:#e2f5ed}
body{margin:0;background:#f3f6f6;color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main,header>div{max-width:1270px;margin:auto;padding:0 3vw}
header{background:var(--ink);color:white}
header>div,.row,nav{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
header>div{height:58px}
header b{font-size:18px;letter-spacing:-.5px}
header span{color:#a8d8d0}
h1,h2,p{margin:0}
h1{font-size:clamp(24px,3vw,34px);letter-spacing:-1px}
h2{font-size:17px;letter-spacing:-.3px}
p,small,footer{color:var(--mute)}
small{font-size:12px}
section,aside,article,dialog{border:1px solid var(--line);background:white;border-radius:14px;padding:20px;min-width:0}
.grid{display:grid;grid-template-columns:2fr 1fr;gap:16px;margin:18px 0}
button,input,select{background:white;color:inherit;font:inherit;border-radius:7px;border:1px solid #c9d6d7;padding:7px 11px;max-width:100%}
button,select,input[type=range]{cursor:pointer}
button:hover:enabled,tbody tr:hover{background:#f1f8f7}
button:disabled{opacity:.45;cursor:default}
button.primary,button.primary:hover:enabled{background:var(--teal);color:white;border-color:transparent;font-weight:600}
label{display:grid;gap:4px;font-size:13px;color:var(--mute)}
label>*{color:var(--ink)}
.controls{display:flex;flex-wrap:wrap;gap:12px;align-items:end}
.metrics{display:flex;gap:8%;margin:16px 0}
.metrics strong{display:block;font-size:clamp(22px,3vw,32px);letter-spacing:-.8px;line-height:1.25}
.green{color:var(--teal)}
canvas{width:100%;display:block;height:155px;cursor:crosshair}
input[type=range]{width:100%;margin:0;accent-color:var(--teal);padding:0}
.scroller{overflow:auto;margin:15px -20px}
table{border-collapse:collapse;white-space:nowrap;width:100%;text-align:right;font-size:13px}
th,td{padding:10px 18px;border-bottom:1px solid var(--line)}
th{background:#f5f8f8;color:var(--mute);font-size:12px}
th button,td button{border:none;padding:0;background:none;font-weight:600}
td button{color:var(--teal)}
td:first-child,th:first-child,td:nth-child(2),th:nth-child(2){text-align:left}
td:nth-child(2){max-width:290px;overflow:hidden;text-overflow:ellipsis}
tbody tr{cursor:pointer}
mark{border-radius:6px;background:#fff1da;color:#824d00;padding:4px 8px;font-size:12px}
mark.green{background:var(--wash)}
dialog{width:min(590px,94vw);color:inherit}
dialog::backdrop{background:#102f3866}
footer{margin:18px 0 30px;font-size:13px}
@media(max-width:820px){.grid{grid-template-columns:1fr}.metrics{justify-content:space-between;gap:5px}section,aside,article{padding:15px}.scroller{margin:15px -15px}}
</style>
<body>
<header><div><b><svg width="24" height="18" viewBox="0 0 24 18" aria-hidden="true"><path d="M2 16V9M10 16V5M18 16V0" stroke="#60daba" stroke-width="5"/></svg> QuantLab</b><span>EODHD &nbsp; / &nbsp; US ETFs</span></div></header>
<main>
<div class="row" style="margin-top:22px">
<h1>Historical ETF universe</h1><small>Retrospective sample · Current directory labels · Estimated exposures</small>
<div id="loading" role="status">Opening local data…</div>
</div>
<div id="app" hidden>
<div class="grid">
<section>
<div class="row"><h2>Universe over time</h2>
<select id="date" aria-label="Rebalance date"></select></div>
<div class="metrics" id="metrics"></div>
<canvas id="plot" aria-label="Eligible and observed funds by date"></canvas>
<input type="range" id="slider" min="0" aria-label="Select date">
<div class="row" id="bounds"></div>
</section>
<aside>
<div class="row"><h2>Eligibility rules</h2><button id="reset">Reset</button></div>
<div id="rules" class="controls" style="margin:14px 0"></div>
<div id="scope" class="controls" style="margin-bottom:12px"></div><h2>Exclusions</h2>
<div id="reasons"></div>
</aside>
</div>
<article>
<div class="row"><h2 id="summary" aria-live="polite"></h2><div class="controls">
<input type="search" aria-label="Search ticker or name" id="q" placeholder="Ticker or fund name">
<select aria-label="Filter results" id="status"></select>
<button class="primary" id="csv">Export CSV ↓</button></div></div>
<div class="scroller"><table><thead id="head"></thead><tbody id="rows"></tbody></table></div>
<nav><small>Choose a ticker to inspect its history</small><div class="row">
<button id="prev">← Previous</button><span id="pages"></span><button id="next">Next →</button></div></nav>
</article>
<footer id="note"></footer>
</div>
</main>
<dialog id="detail"><div class="row"><h2 id="ticker"></h2><button id="close">Close ×</button></div><div id="info"></div></dialog>
<script>
const $=id=>document.getElementById(id), fmt=n=>n==null?'—':n.toLocaleString('en-US'),
esc=value=>String(value??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
async function unpack(){
  const raw=atob('__PAYLOAD__');
  const stream=new Blob([Uint8Array.from(raw,c=>c.charCodeAt(0))]).stream();
  return new Response(stream.pipeThrough(new DecompressionStream('gzip'))).json();
}
function chart(canvas,series,index){
  const w=canvas.clientWidth,h=canvas.clientHeight,d=devicePixelRatio||1;
  canvas.width=w*d; canvas.height=h*d;
  const g=canvas.getContext('2d'), max=Math.max(1,...series.flat());
  g.scale(d,d);
  const x=i=>i*w/Math.max(1,series[0].length-1), y=v=>h-3-v*(h-20)/max;
  for(const [j,values] of series.entries()){
    g.beginPath();values.forEach((v,i)=>g.lineTo(x(i),y(v)));
    g.strokeStyle=j?'#00796b':'#91a7ad';g.lineWidth=2;g.stroke();
    g.lineTo(w,h);g.lineTo(0,h);g.closePath();
    g.fillStyle=j?'#12b89130':'#8da6b41a';g.fill();
  }
  g.fillStyle='#112f35';g.fillRect(Math.min(w-1,x(index)),6,1,h);
  g.beginPath();g.arc(x(index),y(series[1][index]),4,0,Math.PI*2);g.fill();
}
const defaults={price:5,adv:1000000,history:253,clean:252,leverage:false,unknown:true,quarantine:false,dedupe:true};
function qualify(rows,funds,rules=defaults){
  const winners=new Map(), reasons=[];
  rows.forEach(([id,p,a,h,c,ret,group,block],i)=>{
    const [code,,venue,ccy,identity,mandate,asset,region]=funds[id];
    let reason=block?'Blocked':ccy!=='USD'?'Non-USD':
      (rules.venue&&rules.venue!==venue||rules.asset&&rules.asset!==asset||rules.region&&rules.region!==region)?'Outside scope':
      identity==='quarantine'&&!rules.quarantine?'Identity quarantine':
      (mandate==='leveraged'||mandate==='inverse')&&!rules.leverage?'Leveraged or inverse':
      mandate==='unknown'&&!rules.unknown?'Unknown mandate':
      p==null||p<rules.price?'Price':
      a==null||a<rules.adv?'Dollar volume':
      h<rules.history?'Short history':c<rules.clean?'Unreconciled history':'';
    if(!reason&&rules.dedupe&&group){
      const prev=winners.get(group);
      if(prev===undefined)winners.set(group,i);
      else if(a>rows[prev][2]||(a===rows[prev][2]&&code<funds[rows[prev][0]][0])){
        reasons[prev]='Peer duplicate';winners.set(group,i);
      }else reason='Peer duplicate';
    }
    reasons.push(reason);
  });
  return reasons;
}
const labels={price:'Min price ($)',adv:'Min ADV 63 ($)',history:'Traded sessions',clean:'Clean returns',
  leverage:'Allow leveraged & inverse',unknown:'Allow unknown mandates',
  quarantine:'Allow quarantined IDs',dedupe:'Keep one per price peer group'};
const columns=['Ticker','Name','Price','ADV 63','Sessions','Clean','252d return','Status'];
const cash=n=>n==null?'—':'$'+n.toLocaleString('en-US',{maximumFractionDigits:2});
const pct=n=>n==null?'—':(100*n).toFixed(2)+'%';
function start({dates,fills,funds,rows}){
  let t=dates.length-1, rules={...defaults}, counts, reasons, results, page=0, col=3, dir=-1;
  const seen=rows.map(r=>r.length), size=25;
  $('date').innerHTML=dates.map(day=>`<option>${esc(day)}</option>`).join('');
  $('slider').max=t;
  $('bounds').innerHTML=`<small>${esc(dates[0])}</small><small>${esc(dates[t])}</small>`;
  $('rules').innerHTML=Object.entries(defaults).map(([key,v])=>typeof v==='number'?
    `<label style="width:47%">${labels[key]}<input id="${key}" type="number" min="0" step="${key==='price'?'any':1}" required></label>`:
    `<label style="display:block"><input type="checkbox" id="${key}"> ${labels[key]}</label>`).join('');
  $('note').textContent='Retrospective research using EODHD. Current names, identities and mandate labels can reflect later information. Mandate, asset and region are name-based estimates. Observed includes all feeds seen by that close, including inactive ones. Price requires a usable trade. ADV requires 63 consecutive traded sessions. Peers reflect trailing price behavior and may differ economically. Ties go to the highest 63-session average dollar volume, then ticker. Exclusions show the first failed rule. Blocked feeds, non-USD funds and missing price or volume always fail. Sessions count consecutive valid traded days. Clean counts consecutive reconciled returns.';
  const fields=[['venue',2,'Venue'],['asset',6,'Asset'],['region',7,'Region']];
  $('scope').innerHTML=fields.map(([key,i,label])=>'<label>'+label+'<select id="'+key+'"><option value="">All</option>'+
    [...new Set(funds.map(f=>f[i]))].sort().map(v=>'<option>'+esc(v)+'</option>').join('')+'</select></label>').join('');
  $('scope').onchange=refresh;
  function reset(){
    for(const [key] of fields)$(key).value='';
    for(const [k,v] of Object.entries(defaults))$(k)[typeof v==='number'?'value':'checked']=v;
    $('q').value='';$('status').value='eligible';refresh();
  }
  function refresh(){
    for(const [k,v] of Object.entries(defaults)){
      if(!$(k).reportValidity())return;
    }
    for(const [k,v] of Object.entries(defaults))rules[k]=typeof v==='number'?$(k).valueAsNumber:$(k).checked;
    for(const [key] of fields)rules[key]=$(key).value;
    counts=rows.map(day=>qualify(day,funds,rules).filter(x=>!x).length);
    select(t);
  }
  function draw(){chart($('plot'),[seen,counts],t)}
  function select(i){
    t=i;$('date').selectedIndex=i;$('slider').value=i;
    $('loading').textContent='Next session '+(fills[t]||'unavailable');
    reasons=qualify(rows[t],funds,rules);
    const failed=new Map();
    for(const reason of reasons)if(reason)failed.set(reason,(failed.get(reason)||0)+1);
    $('metrics').innerHTML=[['Eligible',counts[t]],['Ever seen',seen[t]],['Excluded',seen[t]-counts[t]]]
      .map(([k,n],i)=>`<div class="${i?'':'green'}">${k}<strong>${fmt(n)}</strong></div>`).join('');
    draw();
    const options=[...failed].sort((a,b)=>b[1]-a[1]);
    $('reasons').innerHTML=options.map(([k,n])=>`<button style="display:flex;justify-content:space-between;width:100%;font-size:12px;padding:3px 0;border:none;border-radius:0;background:linear-gradient(to right,#edf2f2 ${n*100/seen[t]}%,transparent 0)" data-key="${k}">${k}<b>${fmt(n)}</b></button>`).join('')||'No exclusions';
    const old=$('status').value;
    $('status').innerHTML='<option value="eligible">Eligible</option><option value="all">All observed</option><option value="excluded">All excluded</option>'+
      options.map(([k])=>`<option>${k}</option>`).join('');
    if(old)$('status').value=old;
    if(!$('status').value)$('status').value='eligible';
    filter();
  }
  function filter(){
    const q=$('q').value.trim().toLowerCase(),s=$('status').value;
    results=[];
    rows[t].forEach(([id,p,a,h,c,r],i)=>{
      const reason=reasons[i], [code,name]=funds[id];
      if(s!=='all'&&(s==='eligible'?!!reason:s==='excluded'?!reason:s!==reason))return;
      if(q&&!(code+' '+name).toLowerCase().includes(q))return;
      results.push([code,name,p,a,h,c,r,reason||'Eligible',i]);
    });
    results.sort((a,b)=>{
      const x=a[col],y=b[col];
      if(x==null||y==null)return Number(x==null)-Number(y==null);
      return dir*(x<y?-1:x>y?1:0)||a[0].localeCompare(b[0]);
    });
    page=0;paint();
  }
  function paint(){
    const n=results.length,pages=Math.max(1,Math.ceil(n/size));
    $('summary').textContent=fmt(n)+' matching fund'+(n===1?'':'s');
    $('head').innerHTML='<tr>'+columns.map((k,i)=>`<th><button data-col="${i}">${k}${col===i?(dir===1?' ↑':' ↓'):''}</button></th>`).join('')+'</tr>';
    $('rows').innerHTML=results.slice(page*size,page*size+size).map(([code,name,p,a,h,c,r,status,i])=>
      `<tr data-index="${i}"><td><button>${esc(code)}</button></td><td title="${esc(name)}">${esc(name)}</td><td>${cash(p)}</td><td>${cash(a)}</td><td>${fmt(h)}</td><td>${fmt(c)}</td><td>${pct(r)}</td><td><mark class="${reasons[i]?'':'green'}">${status}</mark></td></tr>`).join('')||'<tr><td colspan="8">No funds match. Change the filters or date.</td></tr>';
    $('pages').textContent=(page+1)+' / '+pages;
    $('prev').disabled=!page;$('next').disabled=page+1>=pages;$('csv').disabled=!n;
  }
  function detail(i){
    const [id,,,,,,group,block]=rows[t][i], [code,name,venue,ccy,identity,mandate,asset,region]=funds[id];
    $('ticker').textContent=code+' · '+dates[t];
    const history=[];
    for(let j=t;j>=0;j--){
      const row=rows[j].find(r=>r[0]===id);
      if(!row)continue;
      const [,p,a,h,c,r]=row;
      history.push(`<tr><td>${esc(dates[j])}</td><td>${cash(p)}</td><td>${fmt(h)}</td><td>${fmt(c)}</td><td>${pct(r)}</td></tr>`);
    }
    $('info').innerHTML=`<h2>${esc(name)}</h2><p>${[venue,ccy,identity,mandate,asset,region].map(esc).join(' · ')}</p>
      <p>Price peer group &nbsp; ${esc(group||'None')}</p>
      <b>${reasons[i]||'Eligible'} ${esc(block)}</b>
      <div class="scroller" style="max-height:45vh"><table><thead><tr><th>Date</th><th>Price</th><th>Sessions</th><th>Clean</th><th>252d</th></tr></thead><tbody>${history.join('')}</tbody></table></div>`;
    $('detail').showModal();
  }
  function download(){
    const quote=x=>'"'+(typeof x==='string'&&/^\s*[=+@-]/.test(x)?"'":'')+String(x??'').replaceAll('"','""')+'"';
    const lines=[['Signal','Next session',...columns,'Venue','Currency','Identity','Mandate','Asset','Region','Peer','Block']];
    for(const r of results){
      const row=rows[t][r[8]];
      lines.push([dates[t],fills[t],...r.slice(0,8),...funds[row[0]].slice(2),...row.slice(6)]);
    }
    const csv=lines.map(r=>r.map(quote).join(',')).join('\r\n');
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
    a.download='us-etfs-'+dates[t]+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
  }
  $('rows').onclick=e=>{const tr=e.target.closest('[data-index]');if(tr)detail(+tr.dataset.index)};
  $('close').onclick=()=>$('detail').close();
  $('head').onclick=e=>{
    const i=e.target.dataset.col;if(i==null)return;
    dir=col===+i?-dir:(+i<2?1:-1);col=+i;filter();
  };
  $('prev').onclick=()=>{page--;paint()};$('next').onclick=()=>{page++;paint()};
  $('q').oninput=$('status').onchange=filter;
  $('reasons').onclick=e=>{
    const button=e.target.closest('button');if(!button)return;
    $('status').value=button.dataset.key;$('q').value='';filter();
  };
  $('date').onchange=()=>select($('date').selectedIndex);
  $('slider').oninput=()=>select(+$('slider').value);
  $('plot').onclick=e=>select(Math.round(e.offsetX/$('plot').clientWidth*(dates.length-1)));
  $('rules').onchange=refresh;$('reset').onclick=reset;$('csv').onclick=download;
  window.addEventListener('resize',draw);
  $('app').hidden=false;reset();
}
unpack().then(start).catch(err=>{$('loading').textContent='Could not open universe. '+err.message});
</script></body></html>"""
