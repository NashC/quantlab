"use strict";
// Range endpoints are indices of saved closes. All dates use the same session scale.
function moveBounds(start,end,part,delta,last){
  const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
  if(part==='start') return [clamp(start+delta,0,end-1),end];
  if(part==='end') return [start,clamp(end+delta,start+1,last)];
  const shift=clamp(delta,-start,last-end);
  return [start+shift,end+shift];
}

function setupNavigator(id){
  const root=$(id);
  if(last<1) return ()=>{};
  const path=wealth[0], min=Math.min(...path), span=Math.max(...path)-min||1;
  const line=path.map((v,i)=>(i?'L':'M')+(1000*i/last).toFixed(2)+','+(36-31*(v-min)/span).toFixed(2)).join('');
  root.innerHTML=`<div class="rangeTrack">
    <svg aria-hidden="true" viewBox="0 0 1000 40" preserveAspectRatio="none">
      <path d="${line}V40H0Z" fill="currentColor" opacity=".13"/>
      <path d="${line}" stroke="currentColor" stroke-width="1.15" vector-effect="non-scaling-stroke" fill="none"/>
    </svg>
    <div data-part="move" title="Drag to pan" class="selection"></div>
    ${['start','end'].map(k=>`<div data-part="${k}" role="slider" tabindex="0" aria-label="Chart ${k} date" title="Drag or use arrow keys to adjust ${k}. Shift and arrows pan the range."></div>`).join('')}
  </div>
  <div class="rangeFoot"><button class="tradeToggle" title="Show or hide trade markers" aria-label="Trade markers"><i>▲</i><i>▼</i> Trades</button>
    <span>Drag to zoom</span><output></output><button class="resetRange">Reset</button></div>`;
  const track=root.firstElementChild;
  const [move,a,b]=track.querySelectorAll('[data-part]');
  const output=root.querySelector('output');
  if(id==='timelineNav') output.id='spanLabel';
  const reset=root.querySelector('.resetRange');
  const toggle=root.querySelector('.tradeToggle');
  const pc=i=>100*i/last+'%';
  const paint=(start,end)=>{
    track.style.setProperty('--start',pc(start));
    track.style.setProperty('--end',pc(end));
    move.style.left=a.style.left=pc(start);
    move.style.right=pc(last-end);
    b.style.left=pc(end);
    for(const [el,i,lo,hi] of [[a,start,0,end-1],[b,end,start+1,last]]){
      el.setAttribute('aria-valuemin',lo);
      el.setAttribute('aria-valuemax',hi);
      el.setAttribute('aria-valuenow',i);
      el.setAttribute('aria-valuetext',dateLabel(dates[i]));
    }
    output.textContent=rangeLabel(start,end);
    reset.disabled=start===0 && end===last;
    toggle.setAttribute('aria-pressed',showTrades);
  };
  reset.onclick=()=>timeline.selectRange('All');
  toggle.onclick=()=>{
    showTrades=!showTrades;
    if($('timeline').hidden) plot();
    else timeline.show();
  };
  const offset=e=>Math.round((e.clientX-track.getBoundingClientRect().left)/track.clientWidth*last);
  let drag;
  track.onpointerdown=e=>{
    if(e.button!==0 || !e.isPrimary) return;
    const {start,end}=timeline.bounds();
    const origin=offset(e);
    let part=e.target.dataset.part;
    if(!part) part=origin<start?'start':'end';
    // Split the hit area when a narrow range brings the handles together.
    if(part!=='move' && (end-start)*track.clientWidth/last<22)
      part=origin<(start+end)/2?'start':'end';
    track.setPointerCapture(e.pointerId);
    drag={id:e.pointerId,start,end,part,origin:e.target.dataset.part?origin:part==='start'?start:end};
  };
  function change(e){
    const {start,end,part,origin}=drag;
    return moveBounds(start,end,part,offset(e)-origin,last);
  }
  track.onpointermove=e=>{if(drag?.id===e.pointerId) paint(...change(e))};
  track.onpointerup=e=>{
    if(drag?.id!==e.pointerId) return;
    const [start,end]=change(e);
    const changed=start!==drag.start || end!==drag.end;
    drag=null;
    if(changed) timeline.custom(start,end);
  };
  track.onlostpointercapture=()=>{
    if(drag) paint(drag.start,drag.end);
    drag=null;
  };
  track.onkeydown=e=>{
    const delta={ArrowLeft:-1,ArrowRight:1,Home:-last,End:last,PageDown:-21,PageUp:21}[e.key];
    if(delta===undefined) return;
    e.preventDefault();
    const {start,end}=timeline.bounds();
    const part=e.shiftKey?'move':e.target.dataset.part;
    const [from,to]=moveBounds(start,end,part,delta,last);
    if(from!==start || to!==end) timeline.custom(from,to);
  };
  return paint;
}

// One gesture for a standalone plot or a stack. Commit only on release.
function brushChart(root,scale,hover,tap,clear){
  let drag;
  const index=(clientX,{left,right,start,end})=>
    Math.min(end,Math.max(start,Math.round(start+(clientX-left)/(right-left)*(end-start))));
  function cancel(){
    drag=null;
    root.querySelectorAll('.brush').forEach(el=>el.remove());
    clear();
  }
  root.onpointerdown=e=>{
    const svg=e.target.closest('svg');
    if(!svg || !e.isPrimary || e.button!==0) return;
    const axis=scale(svg);
    const mark=e.target.closest('[data-fill]');
    const i=mark?+mark.dataset.fill:index(e.clientX,axis);
    drag={id:e.pointerId,x:e.clientX,axis,i,mark};
    root.setPointerCapture(e.pointerId);
    hover(i);
  };
  root.onpointermove=e=>{
    if(drag){
      if(drag.id!==e.pointerId || (Math.abs(e.clientX-drag.x)<6 && !drag.active)) return;
      drag.active=true;
      const {axis,i}=drag;
      const j=index(e.clientX,axis);
      const width=(axis.right-axis.left)/(axis.end-axis.start||1);
      clear();
      for(const svg of root.querySelectorAll('svg')){
        let band=svg.querySelector('.brush');
        if(!band){
          svg.insertAdjacentHTML('beforeend','<rect class="brush" height="100%"/>');
          band=svg.lastElementChild;
        }
        band.setAttribute('x',axis.left-svg.getBoundingClientRect().left+(Math.min(i,j)-axis.start)*width);
        band.setAttribute('width',Math.abs(i-j)*width);
      }
      return;
    }
    const svg=e.target.closest('svg');
    if(!svg || e.pointerType==='touch') return;
    const mark=e.target.closest('[data-fill]');
    hover(mark?+mark.dataset.fill:index(e.clientX,scale(svg)));
  };
  root.onpointerup=e=>{
    if(drag?.id!==e.pointerId) return;
    const {i,axis,mark,active}=drag;
    drag=null;
    if(!active) return tap(i,!!mark);
    const j=index(e.clientX,axis);
    cancel();
    if(i!==j) timeline.custom(Math.min(i,j),Math.max(i,j));
  };
  root.onpointerleave=e=>{if(!drag && e.pointerType!=='touch') clear()};
  root.onlostpointercapture=()=>{if(drag) cancel()};
}

function tradeMarks(start,end,x,y,values){
  if(!showTrades) return '';
  return fills.filter(t=>t.i>=start && t.i<=end).map(({i,d})=>{
    const spy=d.target==='SPY';
    const dy=spy?8:-8;
    return `<g data-fill="${i}" transform="translate(${x(i)} ${y(values[i])})">
      <path d="M0 0v${dy}" stroke="var(--muted)"/>
      <g transform="translate(0 ${dy})"><circle r="8" fill="transparent"/>
      <path d="M0 -6L6 5H-6Z" transform="rotate(${spy?0:180})" fill="${spy?'var(--spy)':'var(--amber)'}" stroke="var(--panel)" stroke-width="1.4"/></g>
    </g>`;
  }).join('');
}

function chartDates(){
  const {start,end}=timeline.bounds();
  const input=(label,id,i)=>`<label>${label}<input type="date" id="${id}" required min="${dates[0]}" max="${dates[last]}" value="${dates[i]}"></label>`;
  modal('Chart dates',`<form id="dateForm">
    <div>${input('From','dateFrom',start)}${input('Through','dateTo',end)}</div>
    <p id="dateStatus" role="status"></p>
    <div><button type="button" id="fullRun" class="btn">Full run</button><button class="btn primary" id="applyDates">Apply dates</button></div>
    </form><p>Overview and Timeline use the first and last closes within these dates.</p>
    <p><b>Scoring window · ${dates.length} sessions</b><br>${period}<br>Headline metrics, checks and exports always cover the full run.</p><p>${basis}</p>`);
  let a,b;
  function validate(){
    a=dates.findIndex(d=>d>=$('dateFrom').value);
    b=dates.findLastIndex(d=>d<=$('dateTo').value);
    const valid=$('dateForm').checkValidity() && a>=0 && b>a;
    $('applyDates').disabled=!valid;
    $('dateStatus').textContent=valid?rangeLabel(a,b)+' · '+fmt(b-a+1,0)+' closes':'Include at least two saved closes.';
  }
  $('dateForm').oninput=validate;
  $('fullRun').onclick=()=>{$('info').close();timeline.selectRange('All')};
  $('dateForm').onsubmit=e=>{
    e.preventDefault();
    validate();
    if($('applyDates').disabled) return;
    $('info').close();
    timeline.custom(a,b);
  };
  validate();
}
