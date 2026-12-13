"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($('data').textContent);
const {metrics, diagnostics: diag, wealth, dates, losses, held, decisions} = data;
const [trend, spy, mix] = metrics.portfolios;
const names = ['Trend v1','SPY','80/20 mix'];
const colors = ['var(--accent)','var(--spy)','var(--mix)'];
const synthetic = metrics.data_kind === 'synthetic';
const fixture = synthetic && !!data.run;
const cash = +metrics.starting_cash_usd;
const last = dates.length - 1;
const NA = '—';
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const fmt = (x,n=2) => x == null ? NA : (+x===0 ? 0 : +x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n});
const usd = (x,n=2) => x == null || x === '' ? NA : '$'+fmt(x,n);
const signed = x => x>0 ? '+' : '';
const pct = (x,n=2,sign=false) => x == null ? NA : (sign?signed(x):'')+fmt(100*x,n)+'%';
const pp = x => signed(x)+fmt(x*100)+' pp';
const stamp = d => new Date(d+'T00:00:00Z');
const dateLabel = (d,options={month:'short',year:'numeric',day:'numeric'}) =>
  d === 'initial_cash' ? 'Initial cash' : stamp(d).toLocaleDateString('en-US',{...options,timeZone:'UTC'});
const period = dateLabel(dates[0])+' – '+dateLabel(dates[last]);
const provider = synthetic ? 'Invented data' : data.provider || 'Unavailable';
const snapshot = metrics.snapshot_sha256 || 'Unavailable';
const healthBody = document.querySelector('#market-health .mh-body');
if (healthBody) {
  const research = document.createElement('p');
  research.id = 'research-source';
  research.innerHTML = `<a href="#details">Research inputs</a> · ${esc(provider)} · ${period} · Snapshot <code>${esc(snapshot.slice(0,12))}</code>`;
  healthBody.prepend(research);
}
const icons = {
  expand:'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
  shrink:'M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5',
  chevron:'M9 6l6 6-6 6',
  shield:'M12 3c3 2 6 3 9 3v6q0 6-9 10-9-4-9-10V6q4 0 9-3Zm-4 9 3 3 5-6',

  timeline:'M3 3v18h18M6 11l4-4 4 2 6-6M6 17l5-3 4 2 5-4',
  decline:'M2 5l6 8 4-5 6 11 4-6M2 21h20',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  pulse:'M2 12h5l3-9 4 18 3-9h5',
  ledger:'M4 4h16v16H4zM4 9h16M4 14.5h16M10 9v11',
  layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  calendar:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2zM7 3v4M17 3v4M3 10h18',
  moon:'M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 2.8q-1 .4-1 2M12 17h.01',
  download:'M12 3v12m-5-5 5 5 5-5M3 15v4q0 2 2 2h14q2 0 2-2v-4',
  down:'M6 9l6 6 6-6', right:'M4 12h16m-6-6 6 6-6 6',
  rise:'M5 19 19 5H6m13 0v13',fall:'M5 5l14 14H6m13 0V6',
  flask:'M9 3h6m-5 0v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5M12 7.5h.01',
  check:'M5 12l4.5 4.5L19 7', close:'M6 6l12 12M6 18 18 6'
};
function icon(key,size=18,weight=1.8) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${weight}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[key]}"/></svg>`;
}
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
const dot = i => `<span class="dot" style="--c:${colors[i]}"></span>${names[i]}`;
const bar = (name,action='') => `<div class="bar"><h2>${name}</h2>${action}</div>`;
function table(head,rows) {
  return `<div class="scroll"><table><thead><tr>${head.map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
const panel = (name,body,aside='')=>`<article>${bar(name,aside)}${body}</article>`;
const note = s=>`<p class="note">${s}</p>`;
const infoButton = (key,name)=>`<button class="info" data-tip="${key}" aria-label="About ${name}">${icon('info',14)}</button>`;
const tips = {};
function modal(title,html) {
  $('modalTitle').textContent=title;
  $('content').innerHTML=html;
  $('info').showModal();
  $('info').scrollTop=0;
}
$('close').onclick=()=>$('info').close();
$('content').addEventListener('click',e=>{
  const date=e.target.closest('.metric-trace [data-close]');
  if(!date) return;
  $('info').close();
  timeline.previewClose(+date.dataset.close);
});
for(const dialog of document.querySelectorAll('dialog')){
  dialog.addEventListener('click',e=>{
    if(e.target!==dialog) return;
    const rect=dialog.getBoundingClientRect();
    if(e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom) dialog.close();
  });
}
$('theme').onclick=()=> {
  const dark=document.documentElement.classList.toggle('dark');
  $('theme').innerHTML=icon(dark?'sun':'moon');
};
const stage = fixture?'Synthetic fixture':synthetic?'Synthetic demo':metrics.stage==='exploratory'?'Exploratory':'Frozen historical';
const basis = synthetic ? 'Invented prices for testing only. These results provide no evidence of investment performance.' :
  'Historical simulation with modeled cutoffs and closing fills. Actual execution is untested.';
$('stage').innerHTML = icon(synthetic?'flask':'layers',14)+stage;
$('strategy').textContent=fixture?'Accounting fixture':'SPY / BIL Trend';
if(fixture) names[0]='Fixture';
$('meta').innerHTML=fixture?'Scheduled targets · Accounting check only':`<b>trend-v1</b><i></i>Weekly<i></i>200-session SMA<i></i>5 bps per leg`;
const rangeLabel=(a,b)=>dateLabel(dates[a])+' – '+dateLabel(dates[b]);
function updateDates(){
  const charts=!$('overview').hidden || !$('timeline').hidden;
  const {start,end}=charts?timeline.bounds():{start:0,end:last};
  const button=$('dates'), label=rangeLabel(start,end);
  const compact=i=>dateLabel(dates[i],{month:'numeric',day:'numeric',year:'2-digit'});
  const scoped=start!==0 || end!==last;
  const prefix=scoped?'Chart · ':'';
  button.innerHTML=icon('calendar')+`<span class="full-period">${prefix}${label}</span><span class="short-period">${compact(start)} – ${compact(end)}</span>`;
  button.title=(charts?'Chart dates':'Scoring window')+' · '+label;
  button.setAttribute('aria-label',button.title);
  button.classList.toggle('selected',scoped);
  $('overview').classList.toggle('scoped',scoped);
  button.onclick=charts && last>0 ? chartDates : scoringDetails;
}
$('source').textContent=stage+' · '+dates.length.toLocaleString('en-US')+' sessions · USD';
const scoringDetails=()=>modal('Scoring window',`<p><b>${period}</b> · ${dates.length} sessions</p><p>Metric differences use the selected benchmark. All research checks use the original thresholds and the complete run. Use the chart range controls to inspect shorter periods without changing the research window.</p><p>${basis}</p>`);
$('help').onclick=()=>modal('Reading the dashboard',`<p>${basis}</p>
<p><b>Overview</b> compares the strategy with buy-and-hold SPY and a passive 80% SPY, 20% BIL portfolio that drifts after entry. Differences are in percentage points (pp). Select CAGR or Max drawdown to see the formula and saved balances.</p>
<p><b>Equity curve</b> shows net wealth. The legend reports returns over the selected period. Shorter periods start at the last close on or before the calendar boundary. Drawdowns always use the running peak since entry.</p>
<p>Drag across a chart to zoom. Drag the handles below it to resize the range or drag the selected area to pan. Use the calendar for exact dates. Blue ▲ marks trades into SPY and amber ▼ marks trades into BIL. Select a marker for context. Toggle lines in the legend. Inspect a session with the pointer, arrow keys, Home or End.</p>
<p><b>Timeline</b> lines up net wealth, drawdown, relative wealth, rolling measures and positions. Move across any chart, click or tap to pin a date, then use the arrow keys to step through closes. Escape releases the pin. Select a trade to see its signal and fees. Select a heatmap value to zoom to the exact window, then restore the previous view.</p>
<p><b>Drawdowns</b> compares losses and rebounds on common SPY dates. The holding strips show the position earning each interval. Inspect a close to see the position held afterward.</p>
<p><b>Diagnostics</b> explains the screen. When saved contributions are available, the waterfall separates exposure, timing and costs versus SPY. Select a date in <b>Trade ledger</b> to trace a decision. <b>Run details</b> records the evidence stage and assumptions.</p>
`);
function menu(trigger,id,items) {
  const button=$(trigger), popup=$(id);
  button.insertAdjacentHTML('beforeend',icon('down',15));
  button.onclick=()=>{
    const open=popup.hidden;
    closeMenus();
    popup.hidden=!open;
    button.setAttribute('aria-expanded',open);
  };
  popup.replaceChildren();
  for(const [label,action] of items) {
    const option=document.createElement('button');
    option.textContent=label;
    option.onclick=()=>{closeMenus();action();button.focus()};
    popup.append(option);
  }
}
function closeMenus() {
  document.querySelectorAll('.popup').forEach(el=>el.hidden=true);
  document.querySelectorAll('[aria-expanded]').forEach(el=>el.setAttribute('aria-expanded','false'));
}
document.addEventListener('click',e=>{
  if(!e.target.closest('.menu')) closeMenus();
  const key=e.target.closest('[data-tip]')?.dataset.tip;
  if(key) modal(...tips[key]);
});
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape') return;
  const menu=document.querySelector('.popup:not([hidden])');
  if(menu){
    e.preventDefault();
    menu.previousElementSibling.focus();
    closeMenus();
  }
});

function spark(values,color,id) {
  if(values.length<2) return '';
  // Use the actual time axis and keep the extrema, including short-lived troughs.
  const indices = new Set([0,values.length-1]);
  const stride = Math.ceil(values.length/48);
  for (let start=0;start<values.length;start+=stride) {
    let lo=start,hi=start;
    for(let j=start+1;j<Math.min(start+stride,values.length);j++){
      if(values[j]<values[lo]) lo=j;
      if(values[j]>values[hi]) hi=j;
    }
    indices.add(lo);
    indices.add(hi);
  }
  const points=[...indices].sort((a,b)=>a-b);
  const low=Math.min(...values), span=Math.max(...values)-low||1;
  const path=points.map((x,i)=>`${i?'L':'M'}${100*x/(values.length-1)},${43-38*(values[x]-low)/span}`).join('');
  return `<svg class="spark" viewBox="0 0 100 50" preserveAspectRatio="none" aria-hidden="true" style="color:${color}">
    <defs><linearGradient id="s${id}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".18"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
    <path d="${path}V50H0Z" fill="url(#s${id})"/><path d="${path}" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="1.65" vector-effect="non-scaling-stroke"/></svg>`;
}
function setBenchmark(b){
  $('baseline').value=b;
  cards();
  researchBrief();
  if(!$('timeline').hidden) timeline.show();
  if(!$('overview').hidden) distribution();
  if(!$('drawdowns').hidden) refreshDrawdowns();
}
$('baseline').onchange=()=>setBenchmark(+$('baseline').value);
function cards(){
  const benchmark = +$('baseline').value;
  const control = metrics.portfolios[benchmark];
  const label = benchmark===1 ? 'SPY' : '80/20';
  const w=wealth[0], rolling=[], vol=[];
  const returns=w.slice(1).map((v,i)=>v/w[i]-1);
  for(let i=63;i<=returns.length;i++){
    const block=returns.slice(i-63,i),mean=block.reduce((a,b)=>a+b,0)/block.length;
    vol.push(Math.sqrt(252*block.reduce((a,b)=>a+(b-mean)**2,0)/62));
    if(i>=252) rolling.push(w[i]/w[i-252]-1);
  }
  // A connected sparkline would silently bridge missing exchange sessions.
  if(data.sessionBreaks?.length) rolling.length=vol.length=0;
  const fields=[
    ['Total return','net_growth',w,'var(--accent)','Net growth from initial cash after all modeled fees. The line shows wealth over the full sample.'],
    ['CAGR','cagr',rolling,'var(--spy)',null],
    ['Max drawdown','max_drawdown',losses[0],'var(--red)',null],
    ['Annualized volatility','volatility_annualized',vol,'var(--mix)','Sample standard deviation of daily net returns after entry, scaled by √252. The line shows trailing 63-session volatility.']
  ];
  $('cards').innerHTML=fields.map(([name,key,series,color,description],i)=>{
    const factor=i===2?-1:1;
    const value=trend[key]===null?null:factor*trend[key];
    const diff=value-factor*control[key];
    tips[key]=[name,key==='cagr' || key==='max_drawdown'
      ? metricDetails(key,benchmark)
      : description+' The comparison shows the strategy minus '+label+' in percentage points.'];
    const delta=value===null?NA:`<b class="${diff===0?'':(i===3?diff<0:diff>0)?'good':'bad'}">${diff===0?'':icon(diff>0?'rise':'fall',14,2.3)}${pp(diff)}</b> vs ${label}`;
    return `<div class="metric">
      <button class="metric-label" data-tip="${key}" aria-label="About ${name}">${name}${icon('info',14)}</button>
      <strong>${pct(value)}</strong><small>${delta}</small>${spark(series,color,i)}</div>`;
  }).join('');
}
function comparison() {
  tips.portfolio=['Portfolio comparison','Each portfolio starts with the same cash and pays the same fee per dollar traded. Exposure is the average SPY weight earning each interval’s return. Beta uses daily adjusted SPY returns. The passive mix is never rebalanced.'];
  const controls=`<div class="switch" role="group" aria-label="Portfolio measures">
    <button aria-pressed="true">Performance</button><button aria-pressed="false">Exposure &amp; costs</button>
  </div>`;
  $('comparison').innerHTML=bar('Portfolio comparison '+infoButton('portfolio','portfolio comparison'),controls)+
    '<div id="measures"></div>';
  const buttons=[...$('comparison').querySelectorAll('.switch button')];
  function update(costs) {
    buttons.forEach((b,i)=>b.setAttribute('aria-pressed',i===Number(costs)));
    const fields=costs
      ? ['Portfolio','SPY min','SPY mean','SPY max','Turnover','Fees','Gross return','Net return']
      : ['Portfolio','Ending wealth','Total return','CAGR','Max drawdown','Volatility','SPY beta','SPY exposure','Fees'];
    const rows=metrics.portfolios.map((p,i)=>costs
      ? [dot(i), ...p.close_spy_weight_range.map(x=>pct(x,1)),fmt(p.turnover)+'×',usd(p.fees_usd),pct(p.gross_growth),pct(p.net_growth)]
      : [dot(i),usd(p.ending_wealth_usd),pct(p.net_growth),pct(p.cagr),pct(-p.max_drawdown),pct(p.volatility_annualized),
        fmt(p.spy_beta),pct(p.average_earned_spy_weight,1),usd(p.fees_usd)]);
    const caption=costs
      ? 'SPY weights are measured after each close. Turnover sums traded dollars divided by pre-trade wealth at each fill, including entry and both legs of each switch.'
      : 'Starting capital of '+usd(cash,cash%1?2:0)+' per portfolio. Returns include modeled trading fees.';
    // Rotate the table on narrow screens so all three portfolios stay in view.
    const compact=fields.slice(1).map((name,j)=>[name,...rows.map(row=>row[j+1])]);
    $('measures').innerHTML=table(fields,rows)+table(['Metric',...rows.map(row=>row[0])],compact)+note(caption);
  }
  buttons.forEach((b,i)=>b.onclick=()=>update(i===1));
  update(false);
}
function monthly(index=0) {
  const years={};
  dates.forEach((day,i)=>{
    const year=day.slice(0,4),month=+day.slice(5,7)-1;
    const row=years[year]??=Array(13).fill(null);
    const change=wealth[index][i]/(i?wealth[index][i-1]:cash);
    for(const j of [month,12]) row[j]=(1+row[j])*change-1;
  });
  const head=['Year','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec','Year total'];
  const options=names.map((name,i)=>`<option value="${i}">${name}</option>`).join('');
  $('monthly').innerHTML=bar('Monthly returns',`<select id="portfolio" aria-label="Monthly returns portfolio">${options}</select>`)+
    `<div class="scroll"><table><thead><tr>${head.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>`+
    Object.entries(years).reverse().map(([year,row])=>`<tr><td>${year}</td>`+row.map((r,j)=>
      `<td class="heat" style="--heat:color-mix(in srgb,var(--${r<0?'red':'green'}) ${r===null||j===12?0:Math.min(38,4+Math.abs(r)*370)}%,transparent)" title="${pct(r)}">${pct(r,1)}</td>`).join('')+'</tr>').join('')+'</tbody></table></div>'+note('Net returns within the scoring window. The first and last periods may be partial.');
  $('portfolio').value=index;
  $('portfolio').onchange=e=>{monthly(+e.target.value);$('portfolio').focus()};
}
const frozen = metrics.stage==='frozen_historical';
const pending = frozen && !data.replay;
const owner = data.ownerDecision;
const ownerStatus = {
  stop:'Archived by owner. Paper observation is closed.',
  finish:'Owner decision recorded as finish. Check the frozen protocol for observation limits.',
  fix:'Owner requested a fix. Paper observation is closed.'
}[owner?.owner_disposition] || 'No owner decision was recorded when this page was created.';
const screen = {archive:'Archive',extend_paper:frozen?'Extend paper':'Meets criteria',
  inconclusive:'Inconclusive',invalid:'Invalid'}[diag?.screen]||'Unavailable';
function screenTag() {
  const verdict=pending?'Pending replay':screen;
  const tone=pending||!diag?'':diag.screen==='extend_paper'?'good':
    ['archive','invalid'].includes(diag.screen)?'bad':'caution';
  return `<span class="tag ${tone}">${verdict}</span>`;
}
function screenReasons(){
  return diag?.reasons.map(r=>r==='Excess depends on the best year'
    ? `Trend fails to beat the passive mix without ${diag.removed_year}` : r).join('. ');
}

function researchBrief(){
  const b=+$('baseline').value, other=metrics.portfolios[b];
  const gap=trend.cagr==null || other.cagr==null ? null : trend.cagr-other.cagr;
  const relief=other.max_drawdown-trend.max_drawdown;
  const ending=wealth[0][last];
  const relative=ending/wealth[b][last]-1;
  const difference=(value,positive,negative)=>Math.abs(value)<.00005 ? 'within 0.01 pp of the benchmark'
    : `<b>${fmt(Math.abs(value)*100)} pp ${value>0?positive:negative}</b>`;
  const headline=fixture?'Scheduled trades test the accounting. No investment screen applies.':
    `Compared with ${names[b]}, ${gap===null?'annual growth was unavailable':'annual growth was '+difference(gap,'higher','lower')} and maximum drawdown was ${difference(relief,'smaller','larger')}.`;
  const brief=$('brief');
  brief.querySelector('summary').innerHTML=`<strong>Research summary</strong>${screenTag()}<span class="headline">${headline}</span>${icon('down',17)}`;
  const item=(label,copy,link,action)=>`<div><h3>${label}</h3><p>${copy}</p><a href="#${link}">${action} ${icon('right',14)}</a></div>`;
  const events=diag?.episodes || [];
  const protection=events.length?`The strategy lost less than SPY in <b>${events.filter(e=>+e.relief>0).length} of ${events.length}</b> declines of 10% or more.`:
    diag?'SPY had no declines of 10% or more.':'No decline diagnostics were recorded.';
  const stresses=Object.values(data.stresses);
  const reasons=diag?.reasons.filter(r=>r!=='Excess depends on the best year');
  const evidence=diag ? `${reasons.length?esc(reasons.join('. '))+'. ':''}<b>${stresses.filter(Boolean).length} of ${stresses.length}</b> stress tests passed. Excluding ${esc(diag.removed_year)}, the best year vs the mix, leaves <b>${signed(diag.remaining_log_excess)}${fmt(100*diag.remaining_log_excess)} log points</b> vs the mix.`
    : 'No archived screen is available for this run.';
  const scope=synthetic?basis:pending?'The frozen result needs a matching replay before review.':
    frozen?'A matching replay was recorded. '+ownerStatus:'Exploratory results cannot qualify for extension.';
  $('findings').innerHTML=item('Net performance',`Starting with ${usd(cash)}, the strategy ended at <b>${usd(ending)}</b> after fees. The difference in ending wealth vs ${names[b]} was <b>${pct(relative,2,true)}</b>.`,'timeline','Trace relative wealth')
    +item('Downside risk',`Maximum drawdown was <b>${pct(-trend.max_drawdown)}</b> vs ${pct(-other.max_drawdown)} for ${names[b]}. ${protection}`,events.length?'drawdowns':'timeline',events.length?'Review declines':'Review drawdowns')
    +item('Evidence',evidence,diag?'diagnostics':'details',diag?'Inspect diagnostics':'View run details')
    +`<p class="scope">${scope}${diag?' The screen uses the full run and both benchmarks.':''}</p>`;
}
function checks() {
  const explanation=screenReasons();
  const reason=explanation?`<p class="reason">${esc(explanation)}.</p>`:'';
  // Prioritize failed criteria without changing the recorded order of the decision rules.
  const rows=[...data.checks].sort((a,b)=>Number(a[2])-Number(b[2]));
  const checks=rows.map(([name,rule,pass,value],i)=>{
    const result=esc(value??(pass?'Pass':'Fail'));
    const status=pass?'Passed':'Failed';
    tips['rule'+i]=[name,`<div class="check-result"><b>${result}</b><span class="tag ${pass?'good':'bad'}">${status}</span></div>
      <p>${esc(rule)}.</p><p>Checks use unrounded values. ${basis}</p>`];
    return `<button class="check ${pass?'':'failed'}" data-tip="rule${i}" aria-label="${name}, ${status}, ${result}. Show criterion">
      <span class="status">${icon(pass?'check':'close',13,2.6)}</span>${name}
      <b>${result}</b>${icon('chevron',14)}</button>`;
  }).join('');
  const count=diag?`<span class="sub">${rows.filter(r=>r[2]).length} of ${rows.length} passed</span>`:'';
  $('checks').innerHTML=bar('Research checks',count)+reason+
    (diag?checks:note('This run has no archived diagnostics.'))+
    `<a class="more" href="${diag?'#diagnostics':'#details'}">${diag?'View diagnostics':'View run details'}${icon('right',16)}</a>`;
}

const modes=['Equity curve','Drawdown','Cumulative return'];
const ranges=fixture?['All']:['1M','3M','6M','1Y','3Y','All'];
let mode=0, visible=[true,true,true], showTrades=true;
const sessionIndex=new Map(dates.map((d,i)=>[d,i]));
const fills=decisions.filter(d=>+d.traded_usd>0).map(d=>({i:sessionIndex.get(d.session),d}));
const fillByIndex=new Map(fills.map(t=>[t.i,t.d]));
const focusChart=$('focusChart');
const chartSlot=$('performance').parentElement;
function setExpanded(expanded){
  const button=$('expand');
  const label=expanded?'Restore chart':'Expand chart';
  button.innerHTML=icon(expanded?'shrink':'expand',17);
  button.title=label;
  button.setAttribute('aria-label',label);
  if(expanded){
    $('performance').insertAdjacentHTML('afterbegin',`<div id="chart-title">${$('strategy').textContent} <span class="badge">${stage}</span></div>`);
    focusChart.append($('performance'));
    focusChart.showModal();
  }else{
    $('chart-title')?.remove();
    chartSlot.prepend($('performance'));
    closeMenus();
  }
  plot();
  button.focus({preventScroll:true});
}
$('expand').onclick=()=>focusChart.open?focusChart.close():setExpanded(true);
focusChart.onclose=()=>setExpanded(false);
focusChart.addEventListener('cancel',e=>{
  if(!$('modes').hidden){e.preventDefault();closeMenus();}
});
function chartControls(){
  const button=$('chartMode');
  button.textContent=modes[mode];
  menu('chartMode','modes',modes.map((name,i)=>[name,()=>{mode=i;chartControls();plot()}]));
  $('ranges').innerHTML=ranges.map(x=>`<button>${x}</button>`).join('');
  for(const btn of $('ranges').children) btn.onclick=()=>timeline.selectRange(btn.textContent);
  $('legend').innerHTML=names.map((name,i)=>`<button aria-pressed="${visible[i]}"><i class="line" style="--c:${colors[i]}"></i>${name}<b></b></button>`).join('');
  [...$('legend').children].forEach((btn,i)=>btn.onclick=()=>{
    if(visible[i]&&visible.filter(Boolean).length===1) return;
    visible[i]=!visible[i];
    btn.setAttribute('aria-pressed',visible[i]);
    plot();
  });
}
function holdingStrip(peak,end,x,h,labelAxis=true) {
  // A position at close i earns the next interval. Never paint the entry fee as equity exposure.
  const compact=x(end)-x(peak)<440;
  let svg = compact ?
    `<text x="${x(peak)-8}" y="${h-15}" text-anchor="end" font-size="10" fill="var(--spy)">SPY</text>
     <text x="${x(peak)-8}" y="${h-3}" text-anchor="end" font-size="10" fill="var(--green)">BIL</text>`
    : labelAxis ? `<text x="${x(peak)-9}" y="${h-9}" text-anchor="end">Held</text>` : '';
  for (let i=peak; i<end;) {
    let j=i+1;
    while (j<end && held[j]===held[i]) j++;
    const color = i<0 ? '--grid' : held[i]==='SPY' ? '--spy' : '--green';
    const label = held[i] || 'Cash';
    if(compact){
      const row=held[i]==='SPY'?h-23:h-11;
      svg+=`<rect x="${x(i)}" width="${x(j)-x(i)}" y="${row}" height="8" fill="var(${color})" opacity=".65"/>`;
      i=j;
      continue;
    }
    svg += `<rect x="${x(i)}" width="${x(j)-x(i)}" y="${h-23}" height="20" fill="var(${color})" opacity=".17"/>
      <rect x="${x(i)}" width="${x(j)-x(i)}" y="${h-23}" height="2" fill="var(${color})"/>`;
    if (x(j)-x(i)>34) svg += `<text x="${(x(i)+x(j))/2}" y="${h-8}" text-anchor="middle" fill="var(--text)">${label}</text>`;
    i=j;
  }
  return svg;
}

function rangeStart(rangeName){
  if(rangeName==='All') return 0;
  const cutoff=stamp(dates[last]);
  const months={'1M':1,'3M':3,'6M':6,'1Y':12,'3Y':36,'5Y':60}[rangeName] || 0;
  // Clamp month ends instead of rolling into the following month.
  const day=cutoff.getUTCDate();
  cutoff.setUTCMonth(cutoff.getUTCMonth()-months+1,0);
  cutoff.setUTCDate(Math.min(day,cutoff.getUTCDate()));
  const boundary=cutoff.toISOString().slice(0,10);
  return Math.max(0,dates.findLastIndex(d=>d<=boundary));
}

// Separate labels in screen space only. Each connector still starts at the true final value.
function endLabels(series,y,right,width,top,bottom,end){
  const labels=series.flatMap((row,i)=>visible[i]?[{
    value:row[end], color:colors[i], at:y(row[end])
  }]:[]).sort((a,b)=>a.at-b.at);
  const gap=25;
  let edge=top;
  for(const item of labels){
    item.center=Math.max(edge,item.at);
    edge=item.center+gap;
  }
  edge=bottom;
  for(const item of labels.slice().reverse()){
    item.center=Math.min(edge,item.center);
    edge=item.center-gap;
  }
  return labels.map(({value,color,at,center})=>{
    const label=mode ? pct(value) : usd(value,Math.abs(value)<1000?2:0);
    return `<g style="color:${color}">
      <path d="M${right} ${at}h4L${right+14} ${center}" stroke="currentColor" opacity=".7" fill="none"/>
      <rect x="${right+14}" y="${center-11}" width="${width-right-14}" height="22" rx="5" fill="currentColor" opacity=".14"/>
      <text x="${(width+right+14)/2}" y="${center+4}" text-anchor="middle" font-weight="600" fill="currentColor">${label}</text>
    </g>`;
  }).join('');
}

function plot(){
  const el=$('plot'),width=el.clientWidth,height=el.clientHeight;
  if(!width) return;
  const {start,end}=timeline.bounds();
  const full=start===0 && end===last;
  updateDates();
  paintOverview(start,end);
  distribution();
  for(const btn of $('ranges').children)
    btn.setAttribute('aria-pressed',end===last && rangeStart(btn.textContent)===start && (start!==0 || btn.textContent==='All'));
  const initial = row=>full ? cash : row[start];
  const series=mode===0 ? wealth : mode===1 ? losses
    : wealth.map(row=>row.map(v=>v/initial(row)-1));
  const windowLabel = full ? 'from initial cash' : 'from '+dateLabel(dates[start]);
  const legendBasis = mode===1 ? 'Drawdown at final visible close' : 'Net return '+windowLabel;
  [...$('legend').children].forEach((button,i)=>{
    const value = mode===1 ? losses[i][end] : wealth[i][end]/initial(wealth[i])-1;
    button.querySelector('b').textContent = pct(value,2,mode!==1);
    button.title=legendBasis;
    button.setAttribute('aria-label',names[i]+' · '+legendBasis+' · '+pct(value));
  });
  $('chartBasis').textContent=mode===1?'Drawdown from prior peak':'Net return '+windowLabel;
  const values=series.filter((_,i)=>visible[i]).flatMap(row=>row.slice(start,end+1));
  const low=Math.min(...values),high=Math.max(...values);
  const span=high-low||Math.abs(high)*.05||.01;
  const raw=span/(width<500?4:5);
  const base=10**Math.floor(Math.log10(raw));
  const step=([1,1.5,2,2.5,3,4,5,6,8,10].find(v=>v*base>=raw)??10)*base;
  const min=low-span*.055, max=high+span*.055;
  const showEnds=width>=620;
  const top=14,bottom=height-(visible[0]?55:31);
  const left=mode?52:width<500?46:63,right=width-(showEnds?88:8);
  const x=i=>left+(right-left)*(i-start)/(end-start||1);
  const y=v=>bottom-(bottom-top)*(v-min)/(max-min);
  const label=v=>mode!==0 ? pct(v,step<.01?2:step<.1?1:0)
    : width<500 && step>=1000 ? usd(v/1000,step%1000?1:0)+'k' : usd(v,step%1?2:0);
  let svg=`<defs><linearGradient id="fill" x2="0" y2="1">
    <stop stop-color="var(--accent)" stop-opacity=".20"/>
    <stop offset="1" stop-color="var(--accent)" stop-opacity=".008"/>
  </linearGradient></defs>`;
  for(let tick=Math.ceil(min/step);tick<=Math.floor(max/step);tick++){
    const v=tick*step, pos=y(v);
    svg+=`<path d="M${left} ${pos}H${right}" stroke="var(--grid)" stroke-dasharray="${tick?'3 4':'none'}"/>
      <text x="${left-10}" y="${pos+4}" text-anchor="end">${label(v)}</text>`;
  }
  const long=end-start>500;
  let ticks=[start];
  if(long) {
    for(let i=start+1;i<=end;i++) if(dates[i].slice(0,4)!==dates[i-1].slice(0,4)&&x(i)-x(ticks.at(-1))>48&&right-x(i)>20) ticks.push(i);
  } else if(end>start) {
    const n=Math.min(Math.max(1,Math.floor((right-left)/81)),end-start);
    ticks=Array.from({length:n+1},(_,i)=>start+Math.round(i*(end-start)/n));
  }
  for(const i of ticks){
    const text=long?dates[i].slice(0,4):dateLabel(dates[i],end-start<100?{month:'short',day:'numeric'}:{month:'short',year:'2-digit'});
    svg+=`<text x="${x(i)}" y="${height-5}" text-anchor="${i===end?'end':i===start?'start':'middle'}">${text}</text>`;
  }
  if (visible[0]) svg+=holdingStrip(start,end,x,height-24);
  let lines='';
  for(const i of [2,1,0]){
    if(!visible[i]) continue;
    const path=series[i].slice(start,end+1).map((v,j)=>(j?'L':'M')+x(start+j).toFixed(2)+','+y(v).toFixed(2)).join('');
    if(!i) svg+=`<path d="${path}V${bottom}H${left}Z" fill="url(#fill)"/>`;
    lines+=`<path d="${path}" fill="none" stroke="${colors[i]}" stroke-width="${i?1.45:2.2}" stroke-linejoin="round" stroke-linecap="round"/><circle cx="${right}" cy="${y(series[i][end])}" r="4" fill="${colors[i]}" stroke="var(--panel)" stroke-width="1.5"/>`;
  }
  if(showEnds) lines+=endLabels(series,y,right,width,top,bottom,end);
  if(visible[0]) lines+=tradeMarks(start,end,x,y,series[0]);
  el.innerHTML=`<svg aria-hidden="true">${svg}${lines}<g id="cursor"></g></svg><div class="tooltip" role="status" hidden></div>`;
  const tip=el.lastElementChild;
  let current=end;
  function inspect(i){
    current=Math.max(start,Math.min(i,end));
    const pos=x(current);
    let marks=`<path d="M${pos} ${top}V${visible[0]?height-27:bottom}" stroke="var(--muted)" stroke-dasharray="3 3"/>`;
    let html=`<b>${dateLabel(dates[current])}</b>`;
    series.forEach((row,j)=>{
      if(!visible[j]) return;
      const v=row[current];
      marks+=`<circle cx="${pos}" cy="${y(v)}" r="4" stroke="var(--panel)" stroke-width="1.5" fill="${colors[j]}"/>`;
      html+=`<div class="bar" style="padding:0"><span>${dot(j)}</span><b>${mode?pct(v):usd(v)}</b></div>`;
    });
    $('cursor').innerHTML=marks;
    tip.innerHTML=html+`<div class="bar muted" style="padding:0">After close <b>${held[current]}</b></div>`;
    const fill=fillByIndex.get(current);
    if(fill && visible[0] && showTrades){
      const signal=fixture?'Scheduled target':fill.target==='SPY'?'Above 200-session SMA':'At or below 200-session SMA';
      tip.innerHTML+=`<div class="fillNote">${fill.previous} → ${fill.target} · ${usd(fill.fees_usd)} fee<br>${signal}</div>`;
    }
    tip.hidden=false;
    tip.style.left=Math.max(0,pos+tip.offsetWidth+12>width?pos-tip.offsetWidth-12:pos+12)+'px';
  }
  const clear=()=>{tip.hidden=true;$('cursor').replaceChildren()};
  // Opening the dialog on pointerup lets a synthesized touch click hit a
  // button in the new dialog. Keep the exact session, then open on click.
  let pendingFill=null;
  el.onclick=()=>{
    const decision=pendingFill;
    pendingFill=null;
    if(decision) inspectDecision(decision);
  };
  brushChart(el,()=>{
    const offset=el.getBoundingClientRect().left;
    return {left:left+offset,right:right+offset,start,end};
  },inspect,(i,mark)=>{
    pendingFill=mark?fillByIndex.get(i):null;
    inspect(i);
  },clear);
  el.onpointercancel=el.onblur=clear;
  el.onkeydown=e=>{
    if(e.key==='Escape') return clear();
    if(e.key==='Enter' && showTrades && visible[0] && fillByIndex.has(current))
      return inspectDecision(fillByIndex.get(current));
    const next={Home:start,End:end,ArrowLeft:current-1,ArrowRight:current+1}[e.key];
    if(next!==undefined){
      e.preventDefault();
      inspect(next);
    }
  };
}

// Keep both block lengths and both benchmarks on one scale per measure.
// The ranges describe the saved paired resamples. They never change the verdict.
function sensitivity(metric) {
  const relief = metric === 'relief';
  const groups = [spy,mix].map(({portfolio},i) => ({
    name:names[i+1],
    observed:+diag.base[portfolio][metric],
    threshold:i ? 0 : relief ? .05 : .02,
    rule:relief ? (i ? '> 0 pp' : '≥ 5 pp') : (i ? '≤ 0 pp' : '≤ 2 pp'),
    blocks:Object.entries(diag.paired_intervals).map(([n,row])=>[n,...row[portfolio][metric]])
  }));
  const extent = groups.flatMap(g=>[g.observed,g.threshold,...g.blocks.flatMap(([,lo,hi])=>[lo,hi])]);
  const min = Math.min(0,...extent), max = Math.max(0,...extent);
  const position = value => 4+92*(value-min)/(max-min);
  const title = relief ? 'Drawdown relief' : 'Annual growth cost';
  return `<div><h3>${title} <span>${relief?'Higher':'Lower'} is better</span></h3>`+
    groups.map(g=>`<div class="estimate">
      <div><b>vs ${g.name} &nbsp; ${pp(g.observed)}</b><span>Target ${g.rule}</span></div>
      ${g.blocks.map(([n,lo,hi])=>`<div class="interval">
        <span>${esc(n)} days</span><span>${pp(lo)}</span>
        <div class="track" aria-hidden="true">
          <i style="left:${position(lo)}%;right:${100-position(hi)}%"></i>
          <em style="left:${position(g.threshold)}%"></em>
          <b style="left:${position(g.observed)}%"></b>
        </div><span>${pp(hi)}</span>
      </div>`).join('')}
    </div>`).join('')+'</div>';
}
// Contributions are additive in log space. Show the relative wealth ratio separately.
function growthBreakdown() {
  const years=Object.entries(diag.annual_log_excess_vs_mix);
  const points=value=>signed(value)+fmt(100*value);
  function bars(rows,highlight) {
    const extent=Math.max(...rows.map(([,v])=>Math.abs(v)))||1;
    return '<div class="contributions">'+rows.map(([label,v])=>{
      const size=50*Math.abs(v)/extent;
      const tone=v<0?'bad':v>0?'good':'muted';
      return `<div class="${highlight===label?'highlight':''}">
        <span>${esc(label)}</span>
        <div class="bar-axis" aria-hidden="true"><i class="${tone}" style="width:${size}%;left:${v<0?50-size:50}%"></i></div>
        <b>${points(v)}</b></div>`;
    }).join('')+'</div>';
  }
  const total=years.reduce((sum,[,value])=>sum+Number(value),0);
  return `<div class="breakdown">
    ${attributionWaterfall()}
    ${panel('Annual contributions vs 80/20',
      note(`Values are in log points. The concentration test removes ${esc(diag.removed_year)}, the largest contribution vs the mix. Positions stay unchanged.`)+
      bars(years,diag.removed_year)+
      `<p class="result">Log points · all years <b>${points(total)}</b></p>
       <p class="result">Log points · without ${esc(diag.removed_year)} <b>${points(diag.remaining_log_excess)}</b></p>`)}
  </div>`;
}
function diagnostics(){
  const dest=$('diagnostics');
  if(!diag){
    dest.innerHTML=panel('Diagnostics unavailable',note('This run has no saved diagnostics. The attribution waterfall needs the original exposure, timing and cost contributions. The comparison below uses the saved closing balances.'))+
      attributionWaterfall();
    return;
  }
  const controls=[spy,mix];
  const events=diag.episodes;
  const stressNames={'180':'180 sessions','220':'220 sessions',fee:'15 bps per leg',delay:'Second close'};
  const tests=[['Base rule',diag.base,metrics.warnings],...Object.entries(stressNames).map(([k,name])=>{
    const variant=diag.stresses[k];
    return [name,variant?.comparison,variant?.warnings||[],data.stresses[k]];
  })];
  const warnings=tests.flatMap(([name,_,list])=>list.map(message=>`<p>${name} · ${esc(message)}</p>`));
  const notices=[];
  if(frozen && owner) notices.push(ownerStatus);
  if(pending) notices.push('Frozen screen pending replay. No matching replay was found when this dashboard was created.');
  if(warnings.length) notices.push('Liquidity warnings in this run. See Diagnostics before interpreting the screen.');
  $('notice').textContent=notices.join(' ');
  const reason=diag.reasons.length ? diag.reasons.map(esc).join('. ')+'.' : 'All numerical checks passed.';
  const scope=synthetic?'Illustrative screen':diag.disposition==='exploratory'?'Exploratory screen':'Frozen screen';
  const verdict=synthetic?basis:diag.disposition==='exploratory'?'Development results cannot qualify for extension.':
    data.replay?ownerStatus:'Pending replay. No extension is authorized.';
  const summary=`<div class="summary">
    <div><strong>${scope} · ${pending?'Pending replay':screen}</strong>${reason}<br>${verdict}</div>
    <div><strong>Protection vs SPY</strong>${events.filter(e=>+e.relief>0).length} of ${events.length} declines protected · ${events.filter(e=>e.recovery).length} recoveries · ${diag.cycles} completed exit cycles.</div>
    <div><strong>Dependence on ${esc(diag.removed_year)}</strong>Removing the strongest relative year leaves ${signed(diag.remaining_log_excess)}${fmt(100*diag.remaining_log_excess)} log points vs the mix.</div></div>`;
  const details=metrics.portfolios.map((p,i)=>{
    const d=diag.drawdowns?.[p.portfolio];
    return [dot(i),pct(-p.max_drawdown),d?dateLabel(d.peak):NA,d?dateLabel(d.trough):NA,d?d.recovery?dateLabel(d.recovery):'Open':NA,d?.days_from_trough??NA];
  });
  const explore = events.length ? '<a href="#drawdowns">Explore SPY declines '+icon('right',16)+'</a>' : '';
  dest.innerHTML='<article>'+summary+'</article>'+
    panel('Growth and protection',
      `<div class="sensitivity">${sensitivity('relief')}${sensitivity('cost')}</div>`+
      note('Relief measures the reduction in maximum drawdown. Growth cost measures annual growth given up. Ranges span the 5th to 95th percentiles of 2,000 paired resamples using blocks of 126 or 252 trading days. Block joins break position continuity. These ranges cannot establish odds of success.'),
      '<div class="interval-key"><b></b>Observed<i></i>Range<em></em>Target</div>')+
    growthBreakdown()+
    panel('Worst drawdowns',note('Each portfolio has its own peak and trough. Days run from the trough to recovery or the last mark.')+
      table(['Portfolio','Drawdown','Peak','Trough','Recovery','Days'],details),explore)+
    panel('Stress tests',note('All four variations must retain positive relief vs SPY. Fee and delay tests must also keep growth cost at or below 2 pp. Any liquidity warning blocks extension.')+
      table(['Scenario','SPY relief','SPY cost','Mix relief','Mix cost','Warnings','Stress result'],
        tests.map(([name,base,list,passed])=>{
          if(!base) return [name,NA,NA,NA,NA,NA,'Missing'];
          const status=passed===undefined ? NA : passed ? '<b class="good">Pass</b>' : '<b class="bad">Fail</b>';
          return [name,...controls.flatMap(p=>[pp(base[p.portfolio].relief),pp(base[p.portfolio].cost)]),list.length,status];
        }))+
      (warnings.length?`<div class="copy">${warnings.join('')}</div>`:''));
}

function inspectDecision(d){
  const fields=[
    ['Signal date',dateLabel(d.signal_session)],['Cutoff (UTC)',esc(d.modeled_cutoff_utc)],
    ['Adjusted close',usd(d.signal_adjusted_close,4)],['Trailing mean',usd(d.trailing_mean,4)],
    ['Previous holding',esc(d.previous)],['After close',esc(d.target)],
    ['SPY raw fill',usd(d.spy_raw_fill,4)],['BIL raw fill',usd(d.bil_raw_fill,4)],
    ['Traded',usd(d.traded_usd)],['Fees',usd(d.fees_usd,4)],['Net wealth',usd(d.wealth_after_fees_usd)]
  ];
  const trace=$('timeline').hidden;
  const action=d.previous===d.target ? 'Hold '+d.target : d.previous+' → '+d.target;
  const reason=fixture?'The fixture sets this target in advance.':
    `The adjusted close was ${d.target==='SPY'?'above':'at or below'} the 200-session mean. The previous holding earned the return through the fill.`;
  modal(dateLabel(d.session),`<p><b>${esc(action)}</b> · ${reason}</p><dl>`+
    fields.map(([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join('')+'</dl>'+
      (trace?`<button class="btn" id="traceFill">Show this close in timeline ${icon('right',14)}</button>`:''));
  if(trace) $('traceFill').onclick=()=>{
    $('info').close();
    const {start,end}=timeline.bounds();
    const i=sessionIndex.get(d.session);
    if(!$('overview').hidden && i>=start && i<=end){
      timeline.focusSession(i);
      location.hash='timeline';
    } else timeline.openRange('All',d.session);
  };
}
function ledger(){
  $('ledger').innerHTML='<article>'+bar('Trade ledger',`<div class="actions"><select id="filter" aria-label="Decision type"><option value="trades">Trades only</option><option value="all">All decisions</option><option>SPY</option><option>BIL</option></select><select id="year" aria-label="Decision year"><option value="">All years</option>${[...new Set(decisions.map(d=>d.session.slice(0,4)))].reverse().map(y=>`<option>${esc(y)}</option>`).join('')}</select></div>`)+
    '<div id="trades"></div></article>';
  function update(){
    const filter=$('filter').value;
    const rows=decisions.filter(d=>d.session.startsWith($('year').value)&&(filter==='all'||filter===d.target||(filter==='trades'&&+d.traded_usd))).reverse();
    const fees=rows.reduce((total,d)=>total+Number(d.fees_usd),0);
    const summary=`<div class="ledger-summary"><span><b>${rows.length}</b> ${rows.length===1?'decision':'decisions'} · <b>${usd(fees)}</b> in fees</span><span>Choose a fill date to inspect the decision</span></div>`;
    const columns=['Fill date','Holding','Signal date','Adjusted SPY','Trailing mean','Traded','Fees','Net wealth'];
    const positions=d=>`<span class="position"><span>${d.previous===d.target?'Hold':esc(d.previous)}</span>
        ${d.previous===d.target?'':icon('right',13)}<b class="asset ${d.target==='SPY'?'equity':'bills'}">${esc(d.target)}</b></span>`;
    $('trades').innerHTML=rows.length?summary+table(columns,rows.map((d,i)=>[
      `<button data-row="${i}">${dateLabel(d.session)}${icon('chevron',13)}</button>`,
      positions(d),dateLabel(d.signal_session),usd(d.signal_adjusted_close),usd(d.trailing_mean),
      usd(d.traded_usd),usd(d.fees_usd),usd(d.wealth_after_fees_usd)
    ])):note('No decisions match these filters. Choose another year or decision type.');
    $('trades').onclick=e=>{
      const row=e.target.closest('[data-row]');
      if(!row) return;
      inspectDecision(rows[row.dataset.row]);
    };
  }
  $('filter').onchange=$('year').onchange=update;
  update();
}
function details(){
  const meta=[
    ['Research provider',esc(provider)], ['Scoring window',period],
    ['Sessions',fmt(dates.length,0)], ['Snapshot',esc(snapshot)]
  ];
  if(data.run) meta.push(['Run',esc(data.run)],['Recorded',esc(data.recorded)],['Commit',esc(data.commit)],['Matching replay',esc(data.replay||'None recorded')]);
  if(owner) meta.push(['Owner decision',esc(owner.owner_disposition[0].toUpperCase()+owner.owner_disposition.slice(1))],
    ['Decision time',esc(owner.recorded_at_utc)],['Decision replay',esc(owner.replay_run_id)],['Report SHA-256',esc(owner.report_sha256)]);
  const provenance=data.run?'The dashboard verified the archived hashes when it was created. Check the archive for later replays and owner decisions.':
    'This demo created no archive, replay or owner decision.';
  const step=(title,body)=>`<li><b>${title}</b><p>${body}</p></li>`;
  const rule=fixture?'This fixture uses preassigned targets. Its short horizon makes annualized figures illustrative.':
    'Each Sunday by 18:00 New York time, use the week’s last regular SPY adjusted close. Hold SPY only if the close exceeds its 200-session average, including that close. Otherwise hold BIL.';
  $('details').innerHTML=`<article class="copy">
    <h2>${icon('layers')} Run record</h2><p>${basis}</p>
    <dl>${meta.map(([label,value])=>`<dt>${label}</dt><dd>${value}</dd>`).join('')}</dl>
    <p>${provenance}</p>
    <h3>Research registry</h3>
    ${data.linkedRegistry ? '<p><a href="index.html">Return to research registry</a></p>' : ''}
    <p>Review completed market runs and owner decisions in a separate private page.
    From the checkout with your private QL_HOME set, run <code>uv run --locked --offline python -m quantlab dashboard --registry</code>.</p></article>
    <article class="copy">
      <h2>${icon('pulse')} Strategy and accounting</h2>
      <ol>${step('Set the target',rule)}
      ${step('Model the fill','The previous holding earns the return through the next regular close. The new position takes effect after that close. Trades cost 5 bps per leg.')}
      ${step('Compare net wealth',`Each portfolio starts with ${usd(cash)}. Both passive portfolios buy once. The mix starts at 80% SPY and 20% BIL and drifts with returns. Final positions remain open.`)}</ol>
      <p>Results are pretax. The model excludes settlement and execution failures.</p>
    </article>
    <article class="copy">
      <h2>${icon('shield')} Decision rules</h2>
      <p>Only a valid frozen comparison can support an owner decision.</p>
      <div class="rules">
        <div><b>Archive</b><p>Annual growth cost exceeds 2 pp vs SPY, the mix matches or beats trend on both measures, or trend gives no overall relief despite a qualifying decline.</p></div>
        <div><b>Extend paper observation</b><p>Require at least 5 pp of relief vs SPY, lower drawdown and no growth loss vs the mix, two protected declines, a recovery and two exit cycles. All stresses and liquidity checks must pass. Excess log growth must stay positive without the strongest year.</p></div>
        <div><b>Inconclusive</b><p>The rule avoids rejection but lacks enough evidence for extension. This includes samples with fewer than two SPY declines of at least 10% or fewer than two completed exit cycles.</p></div>
      </div>
    </article>`;
}
function download(name,text,type){
  const url=URL.createObjectURL(new Blob([text],{type}));
  const a=document.createElement('a');
  a.href=url;
  a.download='quantlab-'+(synthetic?'synthetic-':'')+(data.run||'demo')+'-'+name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function csv(name,rows){
  const text=rows.map(row=>row.map(x=>'"'+String(x??'').replaceAll('"','""')+'"').join(',')).join('\r\n');
  download(name+'.csv',text,'text/csv');
}
const timeline=createTimeline();
const paintOverview=setupNavigator('overviewNav');
const exportsList=[
  ['Daily wealth · CSV',()=>csv('wealth',[['stage','session','trend','buy_hold_spy','buy_hold_80_20','holding'],...dates.map((d,i)=>[stage,d,...wealth.map(w=>w[i]),held[i]])])],
  ['All decisions · CSV',()=>csv('decisions',[['stage',...Object.keys(decisions[0])],...decisions.map(d=>[stage,...Object.values(d)])])],
  ['Research results · JSON',()=>download('results.json',JSON.stringify({run:data.run,stage,metrics,diagnostics:diag},null,2),'application/json')]
];
if(last>=252) exportsList.push(['Rolling windows · CSV',()=>timeline.exportWindows()]);
if(data.report) exportsList.push(['Original report · MD',()=>download('report.md',data.report,'text/markdown')]);
menu('export','downloads',exportsList);
let refreshDrawdowns;
function navigate(){
  if($('focusChart').open) $('focusChart').close();
  const page=location.hash.slice(1);
  const active=['timeline','drawdowns','diagnostics','ledger','details'].includes(page)?page:'overview';
  document.querySelectorAll('main section').forEach(el=>el.hidden=el.id!==active);
  document.querySelectorAll('nav a').forEach(el=>{
    if(el.hash==='#'+active) el.setAttribute('aria-current','page');
    else el.removeAttribute('aria-current');
  });
  window.scrollTo(0,0);
  $('compare').hidden=!['overview','timeline','drawdowns'].includes(active);
  updateDates();
  if(active==='timeline') timeline.show();
  if(active==='overview') plot();
  if(active==='drawdowns'){
    refreshDrawdowns??=drawdownExplorer($('drawdowns'));
    refreshDrawdowns();
  }
}
$('findings').onclick=e=>{
  if(e.target.closest('a[href="#timeline"]')){
    e.preventDefault();
    timeline.openRange('All');
  }
};
cards();
researchBrief();
comparison();
monthly();
checks();
diagnostics();
ledger();
details();
chartControls();
navigate();
new ResizeObserver(plot).observe($('plot'));
window.addEventListener('hashchange',navigate);
// Keep the run identity and benchmark controls visible on direct section links.
if(location.hash) window.addEventListener('load',()=>requestAnimationFrame(()=>window.scrollTo(0,0)));
