function createTimeline(){
  const root=$('timeline');
  const events=diag?.episodes || [];
  const day=sessionIndex;
  const decisionsByDate=new Map(decisions.map(d=>[d.session,d]));
  const horizons=[1,3,5];
  const cache=new Map();
  function rolling(n){
    if(!cache.has(n)) cache.set(n,wealth.map(path=>rollingSeries(path,n,data.sessionBreaks)));
    return cache.get(n);
  }
  const measures={
    growth:'Annual return', volatility:'Volatility', sharpe:'Sharpe ratio', sortino:'Sortino ratio'
  };
  const periods=new Map([['All',{start:0,end:last,label:'Full run'}]]);
  for(const label of ['1M','3M','6M','1Y','3Y','5Y']){
    const start=rangeStart(label);
    if(start>0 && start<last) periods.set(label,{start,end:last,label:'Last '+label});
  }
  events.forEach((e,i)=>periods.set('event'+i,{
    start:day.get(e.peak)??0,end:e.recovery?day.get(e.recovery):last,
    trough:day.get(e.trough),label:'Trough · '+dateLabel(e.trough)
  }));
  let interval='All', years=1, measure='growth', current=last, pinned=null;
  let zoom=null, selection=null, paintNavigator, heatmap;
  const bounds=()=>zoom??selection??periods.get(interval);
  let tracks=[], start=0, end=last, left, right;
  const multiple=v=>fmt(v,3)+'×';
  const ratio=v=>fmt(v,2);
  const percent=v=>pct(v,2);
  const option=([k,label])=>`<option value="${k}">${label}</option>`;
  const options=episode=>[...periods].filter(([,p])=>(p.trough!=null)===episode)
    .map(([key,p])=>option([key,p.label])).join('');
  tips.timeline=['Reading the timeline',`<p>Inspect any row to read the same close across all charts. Click or tap to pin a session. Use the arrow keys to step through sessions, Home or End to jump and Escape to release.</p>
    <p>Net wealth includes fees. Drawdowns keep all earlier peaks. Relative wealth divides ${names[0]} wealth by the selected benchmark’s balance. At 1× they are equal. Zooming preserves the original balances and history.</p>
    <p>1Y, 3Y and 5Y use 252, 756 and 1,260 close-to-close returns. Annual return compounds the net change at 252 sessions per year. Volatility uses the sample standard deviation of daily returns times √252.</p>
    <p>Sharpe and Sortino use a zero daily hurdle and the arithmetic daily mean times √252. Sharpe divides by daily sample deviation. Sortino divides by the root mean square of negative returns, counting positive days as zero. Missing history and undefined ratios appear as dashes.</p>
    <p>The gap compares the strategy with the benchmark. Returns and volatility use percentage points. Sharpe and Sortino use ratio differences. Drag across any row to zoom. Pan with the shaded selection below. Blue upward markers show trades into SPY and amber downward markers show trades into BIL. Select a marker to pin its close and use the trade button to inspect it. Pin a date to zoom into its trailing window. The table and rolling CSV include the entire run.</p>
    <p>These overlapping windows describe this run. They do not change any research checks.</p>`];
  function mount(){
    root.innerHTML=`<article id="linked">
      <div class="bar">
        <h2>Linked timeline ${infoButton('timeline','timeline measures')}</h2>
        <div class="timeline-tools">
          <label>Rolling <select id="measure">${Object.entries(measures).map(option).join('')}</select></label>
          <div class="switch" id="horizon" role="group" aria-label="Rolling window">
            ${horizons.map(n=>`<button value="${n}" ${last<252*n?'disabled':''}>${n}Y</button>`).join('')}
          </div>
          <label>Range <select id="period"><option value="custom" hidden>Custom dates</option><option value="fit" hidden>Selected window</option>${options(false)}
            ${events.length?`<optgroup label="SPY declines">${options(true)}</optgroup>`:''}
          </select></label>
        </div>
      </div>
      <div class="inspection">
        <div class="date-nav">
          <button id="prevDay" aria-label="Previous session" title="Previous session">${icon('chevron',15)}</button>
          <strong id="session" aria-live="polite"></strong>
          <button id="nextDay" aria-label="Next session" title="Next session">${icon('chevron',15)}</button>
        </div>
        <span id="position"></span>
        <button id="release" hidden>Unpin ${icon('close',13)}</button>
        <div class="trade-nav">
          <button id="prevFill" aria-label="Previous trade in view" title="Previous trade">${icon('chevron',16)}</button>
          <button id="tradeInfo"></button>
          <button id="nextFill" aria-label="Next trade in view" title="Next trade">${icon('chevron',16)}</button>
        </div>
      </div>
      <div id="stack" tabindex="0" role="group" aria-label="Linked session charts. Use arrow keys, Home or End to inspect a close. Escape releases the pin."></div>
      <div id="timelineNav" class="navigator"></div>
      <div id="chartHelp" class="sub"><span id="cursorHint"></span><button id="fitWindow" hidden></button></div>
    </article>
    <article id="consistency"></article>
    <article id="heatmap"></article>`;
    heatmap=createHeatmap($('heatmap'),horizons,rolling,(horizon,start,end)=>{
      // A full-run cell can fall outside the displayed range. Keep the old
      // pin and measure, even if the user was already inspecting a window.
      const restore=zoom?.restore??{zoom,pinned,years,measure};
      zoom={start,end,restore};
      years=horizon;
      measure='growth';
      pinned=end;
      focusCharts();
    });
    paintNavigator=setupNavigator('timelineNav');
    $('period').onchange=e=>selectRange(e.target.value);
    $('measure').onchange=e=>{measure=e.target.value; show()};
    for(const b of $('horizon').children) b.onclick=()=>{years=+b.value;show()};
    $('fitWindow').onclick=()=>{
      if(zoom?.restore){
        ({zoom,pinned,years,measure}=zoom.restore);
      } else if(zoom){
        pinned=zoom.end;
        zoom=null;
      } else {
        zoom={start:current-years*252,end:current};
        pinned=current;
      }
      focusCharts();
    };
    $('prevDay').onclick=()=>pin(current-1);
    $('nextDay').onclick=()=>pin(current+1);
    $('release').onclick=()=>{unpin();$('stack').focus({preventScroll:true})};
    $('consistency').onclick=e=>{
      const link=e.target.closest('[data-window]');
      if(!link) return;
      years=+link.dataset.window;
      measure='growth';
      selection=null;
      interval='All';
      zoom=null;
      pinned=+link.dataset.end;
      focusCharts();
    };
    const stack=$('stack');
    brushChart(stack,svg=>{
      const offset=svg.getBoundingClientRect().left;
      return {left:left+offset,right:right+offset,start,end};
    },i=>{if(pinned===null && current!==i) inspect(i)},pin,()=>{
      if(pinned===null && current!==end) inspect(end);
    });
    root.onkeydown=e=>{if(e.key==='Escape' && !e.target.closest('select')) unpin()};
    stack.onkeydown=e=>{
      const next={Home:start,End:end,ArrowLeft:current-1,ArrowRight:current+1}[e.key];
      if(next!==undefined){
        e.preventDefault();
        pin(Math.max(start,Math.min(end,next)));
      }
    };
    new ResizeObserver(draw).observe(stack);
  }
  function focusCharts(){
    show();
    $('stack').focus({preventScroll:true});
    $('linked').scrollIntoView({block:'start'});
  }
  function refresh(){
    if(root.hidden) plot();
    else show();
  }
  function selectRange(key){
    zoom=selection=null;
    interval=periods.has(key)?key:'All';
    pinned=periods.get(interval).trough??null;
    refresh();
  }
  function focusSession(i){pinned=i}
  function previewClose(i){
    // A metric is always full-run, even if the shared chart is zoomed.
    const restore=zoom?.metric ? zoom.restore : {zoom,pinned,years,measure};
    zoom={start:0,end:last,metric:true,restore};
    pinned=i;
    location.hash='timeline';
  }
  function custom(a,b,focus=null,portfolio=null){
    if(a===0 && b===last && focus===null) return selectRange('All');
    zoom=null;
    selection={start:a,end:b};
    if(portfolio!==null) Object.assign(selection,{trough:focus,portfolio});
    pinned=focus;
    refresh();
  }
  function openRange(key,session){
    zoom=selection=null;
    interval=periods.has(key)?key:'All';
    pinned=day.get(session)??periods.get(interval).trough??null;
    location.hash='timeline';
  }
  function pin(i){pinned=Math.max(start,Math.min(end,i));inspect(pinned)}
  function unpin(){pinned=null;inspect(end)}
  function show(){
    if(!root.childElementCount) mount();
    const b=+$('baseline').value;
    ({start,end}=bounds());
    updateDates();
    paintNavigator(start,end);
    $('period').value=zoom?'fit':selection?'custom':interval;
    $('measure').value=measure;
    $('measure').disabled=last<252;
    for(const btn of $('horizon').children) btn.setAttribute('aria-pressed',+btn.value===years && !btn.disabled);
    const relative=wealth[0].map((v,i)=>v/wealth[b][i]);
    const pair=rows=>[rows[0],rows[b]];
    tracks=[
      {title:'Net wealth',rows:pair(wealth),format:v=>usd(v)},
      {title:'Drawdown',rows:pair(losses),format:percent,base:0},
      {title:'Relative wealth',rows:[relative],format:multiple,base:1},
      {title:years+'Y '+(measure==='growth'?'annual return':measures[measure]),rows:pair(rolling(years)).map(r=>r[measure]),
        format:['growth','volatility'].includes(measure)?percent:ratio,base:0}
    ];
    $('stack').innerHTML=tracks.map(({title,rows},index)=>`<div class="lane">
      <div class="readout"><h3>${title}</h3>
        ${rows.length===1?`<div><b></b><small>vs ${names[b]}</small></div>`:
          [0,b].map(p=>`<div><span>${dot(p)}</span><b></b></div>`).join('')}
        ${index>=2 ? '<small class="difference"></small>':''}
      </div><svg aria-hidden="true"></svg></div>`).join('')+
      `<div class="lane exposure"><div class="readout"><h3>Held during interval</h3></div><svg aria-hidden="true"></svg></div>`;
    consistency(b);
    heatmap(b);
    draw();
  }
  function consistency(b){
    const warning=data.sessionBreaks?.length
      ? note('Gaps in the saved session calendar. Rolling measures and CSV rows exclude windows across a gap.') : '';
    const rows=horizons.map(n=>{
      const results=rolling(n);
      const stats=windowStats(results[0].growth,results[b].growth,0,last);
      if(!stats) return [n+'Y',NA,NA,NA,NA,NA,NA,NA];
      const {count,wins,ties}=stats;
      const losses=count-wins-ties;
      const share=v=>`${pct(v/count,1)} <small>${fmt(v,0)}</small>`;
      const distribution=`<span class="outcomes" aria-hidden="true"><i style="width:${100*wins/count}%"></i><i style="width:${100*losses/count}%"></i></span>`;
      const link=({i,gap})=>`<button data-window="${n}" data-end="${i}">${pp(gap)} <small>${dateLabel(dates[i])}</small> ${icon('right',14)}</button>`;
      return [n+'Y',fmt(count,0)+distribution,share(wins),share(ties),share(losses),
        pp(stats.median),link(stats.worst),link(stats.best)];
    });
    const fields=['Window','Count','Ahead','Tied','Behind','Median gap','Worst gap','Best gap'];
    const compact=fields.slice(1).map((name,j)=>[name,...rows.map(row=>row[j+1])]);
    $('consistency').innerHTML=bar('Rolling performance vs '+names[b],'<span class="sub">Full run · Annualized return gaps</span>')+
      warning+`<div class="wide-results">${table(fields,rows)}</div><div class="compact-results">${table(['Window',...rows.map(row=>row[0])],compact)}</div>`+
      note('Each horizon includes all complete windows in the run. Percentages include ties in the total. Select a worst or best gap to inspect its dates. Windows overlap and are not independent tests.');
  }
  function exportWindows(){
    const b=+$('baseline').value;
    const rows=[['data_kind','stage','run','benchmark','sessions','start_close','end_close',
      'strategy_annual_return','benchmark_annual_return','annual_return_gap','outcome',
      'strategy_volatility','benchmark_volatility','strategy_sharpe_zero','benchmark_sharpe_zero',
      'strategy_sortino_zero','benchmark_sortino_zero','relative_wealth_since_entry']];
    for(const years of horizons){
      const n=years*252, results=rolling(years);
      for(let i=n;i<=last;i++){
        const gap=rollingGap(results[0].growth[i],results[b].growth[i]);
        if(gap===null) continue;
        const pair=key=>[results[0][key][i],results[b][key][i]];
        rows.push([metrics.data_kind,metrics.stage,data.run||'demo',metrics.portfolios[b].portfolio,
          n,dates[i-n],dates[i],...pair('growth'),gap,gap===0?'tied':gap>0?'ahead':'behind',
          ...pair('volatility'),...pair('sharpe'),...pair('sortino'),wealth[0][i]/wealth[b][i]]);
      }
    }
    csv('rolling-'+metrics.portfolios[b].portfolio,rows);
  }
  const x=i=>left+(right-left)*(i-start)/(end-start||1);
  function draw(){
    const stack=$('stack');
    if(!stack.clientWidth) return;
    const plots=stack.querySelectorAll('.lane>svg');
    const w=plots[0].clientWidth;
    left=w<500?52:72;
    right=w-10;
    const spacing=Math.max(1,Math.floor((right-left)/95));
    const count=Math.max(1,Math.min(end-start>200?Math.floor((end-start)/30):end-start,spacing));
    const ticks=Array.from({length:count+1},(_,i)=>start+Math.round(i*(end-start)/count));
    const b=+$('baseline').value;
    const guide=(h)=>ticks.map(i=>`<path d="M${x(i)} 0V${h}" stroke="var(--line)"/>`).join('');
    tracks.forEach((track,k)=>{
      const {rows,base,format}=track;
      const el=plots[k], h=el.clientHeight;
      track.height=h;
      const points=rows.flatMap(row=>row.slice(start,end+1)).filter(v=>v!=null);
      const low=Math.min(base??Infinity,...points), high=Math.max(base??-Infinity,...points);
      const span=high-low || Math.abs(high)*.02 || .01;
      const min=low===high ? low-span : low;
      const max=low===high ? high+span : high;
      const y=v=>h-15-(v-min)/(max-min)*(h-30);
      track.y=y;
      let svg='<rect class="window" width="0" height="100%" fill="var(--accent)" opacity=".055"/>'+guide(h);
      if(!points.length) {
        const msg=end<years*252?'Needs '+fmt(years*252,0)+' prior sessions':'No complete or defined window';
        svg+=`<text x="${(left+right)/2}" y="${h/2}" text-anchor="middle">${msg}</text>`;
      } else {
        const middle=base!=null && base>min && base<max?base:(min+max)/2;
        const ticksY=[max,min];
        if(Math.min(y(middle)-y(max),y(min)-y(middle))>17) ticksY.push(middle);
        const label=v=>k===0 && Math.abs(v)>=1000 && w<500?usd(v/1000,1)+'k':
          k===0?usd(v,span>100?0:2):format===percent?pct(v,span>.1?1:2):format(v);
        for(const v of ticksY){
          svg+=`<path d="M${left} ${y(v)}H${right}" stroke="var(--grid)" stroke-dasharray="3 4"/>
            <text x="${left-8}" y="${y(v)+4}" text-anchor="end">${label(v)}</text>`;
        }
        if(base!=null) svg+=`<path d="M${left} ${y(base)}H${right}" stroke="var(--soft)" opacity=".65"/>`;
        if(k===3 && start<years*252){
          const limit=x(years*252);
          svg+=`<rect x="${left}" y="0" height="${h}" width="${limit-left}" fill="var(--faint)" opacity=".7"/>`;
          if(limit-left>110) svg+=`<text x="${(limit+left)/2}" y="${h/2}" text-anchor="middle">Building history</text>`;
        }
        for(let j=rows.length-1;j>=0;j--){
          const row=rows[j],color=colors[j?b:0];
          let path='';
          for(let i=start;i<=end;i++){
            if(row[i]==null) continue;
            const px=x(i).toFixed(2), py=y(row[i]).toFixed(2);
            path+=(i===start || row[i-1]==null?'M':'L')+px+','+py;
            if((i===start || row[i-1]==null) && (i===end || row[i+1]==null))
              svg+=`<circle cx="${px}" cy="${py}" r="2.5" fill="${color}"/>`;
          }
          if(k===2){
            const cut=(y(1)-y(max))/(y(min)-y(max));
            svg+=`<defs><linearGradient id="relativeFill" x2="0" y2="1">
              <stop offset="${cut}" stop-color="var(--accent)"/><stop offset="${cut}" stop-color="var(--red)"/>
            </linearGradient></defs><path d="${path}V${y(1)}H${left}Z" fill="url(#relativeFill)" opacity=".2"/>`;
          }
          svg+=`<path d="${path}" fill="none" stroke="${color}" stroke-width="${j?1.35:1.85}" stroke-linejoin="round"/>`;
        }
      }
      if(k===0) svg+=tradeMarks(start,end,x,y,rows[0]);
      const {trough,portfolio=1}=bounds();
      if(k===1 && trough!=null){
        const at=x(trough), flip=at>(left+right)/2;
        const label=names[portfolio]+' trough';
        svg+=`<path d="M${at} 0V${h}" stroke="var(--amber)" stroke-dasharray="3 4"/>
          <text x="${at+(flip?-6:6)}" y="14" text-anchor="${flip?'end':'start'}" fill="var(--amber)"
            stroke="var(--panel)" stroke-width="3" paint-order="stroke">${label}</text>`;
      }
      el.innerHTML=svg+'<g class="hair"></g>';
    });
    const strip=plots[tracks.length];
    strip.innerHTML=holdingStrip(start,end,x,29,false)+
      ticks.map(i=>`<text x="${x(i)}" y="46" text-anchor="${i===start?'start':i===end?'end':'middle'}">${dateLabel(dates[i],end-start>200?{month:'short',year:'numeric'}:{month:'short',day:'numeric'})}</text>`).join('')+
      '<g class="hair"></g>';
    inspect(pinned??end);
  }
  function inspect(i){
    current=i;
    const b=+$('baseline').value;
    const pos=x(i);
    const stack=$('stack');
    const from=i-years*252;
    const broken=from>=0 && data.sessionBreaks?.some(k=>k>from && k<=i);
    const highlight=pinned!==null && from>=0 && !broken;
    const leftEdge=highlight?x(Math.max(start,from)):pos;
    $('cursorHint').textContent=highlight
      ? years+'Y window · '+dateLabel(dates[from])+' – '+dateLabel(dates[i])
      : pinned===null?'Move to inspect · Click or tap to pin · Arrow keys to step'
      : broken?'Incomplete window · Missing or unexpected session':'Less than '+fmt(years*252,0)+' prior sessions';
    $('fitWindow').hidden=!zoom && !highlight;
    $('fitWindow').textContent=zoom?'Restore range':'Zoom to '+years+'Y window';
    $('prevDay').disabled=i===start;
    $('nextDay').disabled=i===end;
    $('session').textContent=dateLabel(dates[i]);
    $('release').hidden=pinned===null;
    $('position').innerHTML=`<span>After close · </span>${held[i]}`;
    $('position').title='After close · '+held[i];
    const trade=fillByIndex.get(i);
    if(trade && showTrades){
      $('position').innerHTML=`<span>${fixture?'Scheduled fill':trade.target==='SPY'?'Above SMA':'At or below SMA'} · </span>${held[i]}`;
    }
    stack.querySelectorAll('.lane').forEach((lane,k)=>{
      const track=tracks[k];
      const readouts=lane.querySelectorAll('b');
      if(track){
        const band=lane.querySelector('.window');
        band.setAttribute('x',leftEdge);
        band.setAttribute('width',pos-leftEdge);
      }
      let marks=`<path d="M${pos} 0V${track?.height??29}" stroke="var(--muted)" stroke-dasharray="${pinned===null?'3 3':'none'}"/>`;
      track?.rows.forEach((row,j)=>{
        const v=row[i];
        readouts[j].textContent=v==null?NA:track.format(v);
        if(v!=null) marks+=`<circle cx="${pos}" cy="${track.y(v)}" r="4" fill="${colors[j?b:0]}" stroke="var(--panel)" stroke-width="1.5"/>`;
      });
      const difference=lane.querySelector('.difference');
      if(difference){
        const relative=k===2;
        const gap=rollingGap(track.rows[0][i],relative?1:track.rows[1][i]);
        const display=gap===null ? NA : relative ? pct(gap,2,true) :
          track.format===percent ? pp(gap) : signed(gap)+fmt(gap);
        difference.textContent=relative?display+' since entry':'Gap '+display;
      }
      lane.querySelector('.hair').innerHTML=marks;
    });
    const decision=decisionsByDate.get(dates[i]);
    const fill=fills.findLast(t=>t.i<=i);
    const prev=fills.findLast(t=>t.i<i && t.i>=start);
    const next=fills.find(t=>t.i>i && t.i<=end);
    $('prevFill').disabled=!prev;
    $('nextFill').disabled=!next;
    $('prevFill').onclick=prev?()=>pin(prev.i):null;
    $('nextFill').onclick=next?()=>pin(next.i):null;
    const button=$('tradeInfo');
    const selected=decision??fill?.d;
    button.disabled=!selected;
    if(decision) {
      button.textContent=+decision.traded_usd
        ? `${decision.previous} → ${decision.target} · ${usd(decision.fees_usd)} fee`
        : `Hold ${decision.target} · View decision`;
    } else {
      button.textContent=fill?'Last trade · '+dateLabel(fill.d.session):'No prior trade';
    }
    button.onclick=selected?()=>inspectDecision(selected):null;
  }
  return {show,openRange,exportWindows,bounds,custom,selectRange,focusSession,previewClose};
}
