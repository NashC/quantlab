"use strict";
// Each observation is wholly inside the selected closes. Never infer a return
// from initial cash to the first mark or fill a missing history with zero.
function returnSample(path,start,end,horizon){
  const values=[];
  for(let i=start+horizon;i<=end;i++) values.push(path[i]/path[i-horizon]-1);
  if(!values.length) return null;
  values.sort((a,b)=>a-b);
  const quantile=q=>{
    const at=(values.length-1)*q, lo=Math.floor(at);
    return values[lo]+(values[Math.ceil(at)]-values[lo])*(at-lo);
  };
  return {values,negative:values.filter(x=>x<0).length/values.length,
    percentiles:[0,.05,.5,.95,1].map(quantile)};
}

// Align bin edges to zero and give both paths exactly the same scale.
function histogram(samples){
  const min=Math.min(0,...samples.map(row=>row[0]));
  const max=Math.max(0,...samples.map(row=>row.at(-1)));
  const raw=(max-min)/22 || .001;
  const unit=10**Math.floor(Math.log10(raw));
  const step=unit*([1,1.25,1.5,2,2.5,3,4,5,6,8,10].find(x=>unit*x>=raw)??10);
  // A price ratio of 99/100 can land just below an exact −1% boundary.
  const bucket=v=>{
    const nearest=Math.round(v/step);
    return v!==0 && nearest!==0 && Math.abs(v-nearest*step)<8*Number.EPSILON
      ? nearest : Math.floor(v/step);
  };
  const left=Math.min(-1,bucket(min)), right=Math.max(1,bucket(max)+1);
  const bins=Array.from({length:right-left},(_,i)=>({
    from:(left+i)*step,to:(left+i+1)*step,counts:samples.map(()=>0)
  }));
  samples.forEach((row,j)=>{
    for(const v of row) bins[bucket(v)-left].counts[j]++;
  });
  return {bins,step,zero:-left,peak:Math.max(...bins.flatMap(b=>b.counts))};
}

let horizon=1, previousDistribution;
function distribution(){
  const root=$('distribution');
  const {start,end}=timeline.bounds(), b=+$('baseline').value;
  const key=[start,end,horizon,b].join('/');
  if(key===previousDistribution) return;
  previousDistribution=key;
  const pair=[0,b];
  if(!root.childElementCount){
    tips.distribution=['Return distribution',`<p>Returns compare net closing balances across 1, 21 or 63 trading intervals. Both closes must be in the chart range. Longer windows overlap.</p>
      <p>Bar height counts observations in the same return band for each portfolio. Bands include the lower bound and exclude the upper bound. Zero belongs on the right of the divider.</p>
      <p>P5, median and P95 interpolate between sorted observations at 5%, 50% and 95%. Loss rate counts strictly negative observations.</p>`];
    root.innerHTML=bar('Return distribution '+infoButton('distribution','return distribution'),
      '<select id="frequency" aria-label="Return horizon"><option value="1">Daily</option><option value="21">21 sessions</option><option value="63">63 sessions</option></select>')+
      '<div id="returnBody"></div>';
    $('frequency').onchange=e=>{horizon=+e.target.value;distribution()};
  }
  const body=$('returnBody');
  const rows=pair.map(p=>returnSample(wealth[p],start,end,horizon));
  if(!rows[0]){
    body.innerHTML=note('This range needs at least '+(horizon+1)+' closes. Choose a shorter return horizon or widen the chart dates.');
    return;
  }
  const count=rows[0].values.length;
  const {bins,peak,step,zero}=histogram(rows.map(row=>row.values));
  const digits=Math.max(1,Number((step*100).toPrecision(8)).toString().split('.')[1]?.length??0);
  const band=k=>pct(bins[k].from,digits)+' to <'+pct(bins[k].to,digits);
  const description=k=>band(k)+' · '+pair.map((p,j)=>names[p]+' '+fmt(bins[k].counts[j],0)).join(' · ');
  const cell=(p,j)=>`<div class="statsColumn"><b>${dot(p)}</b>
    ${[...rows[j].percentiles,rows[j].negative].map(v=>`<span>${pct(v)}</span>`).join('')}</div>`;
  const freq=horizon===1?'daily returns':'overlapping returns';
  body.innerHTML=`<div class="hist">
    <div class="sub">${rangeLabel(start,end)} · ${fmt(count,0)} ${freq} per portfolio</div>
    <div class="bins" style="--zero:${100*zero/bins.length}%" role="group" aria-label="Observation counts by return range. Use arrow keys to inspect adjacent bands.">
      <span class="peakCount">${fmt(peak,0)}</span>
      ${bins.map(({counts},k)=>`<button data-bin="${k}" tabindex="${k===zero?0:-1}" aria-label="${esc(description(k))}">
        ${pair.map((p,j)=>`<i style="background:${colors[p]};height:${counts[j]/peak*100}%;min-height:${counts[j]?1:0}px"></i>`).join('')}
        </button>`).join('')}
    </div>
    <div class="axis"><span>${pct(bins[0].from,digits)}</span>${zero/bins.length>.22 && zero/bins.length<.78?`<b style="left:${100*zero/bins.length}%">0%</b>`:''}<span>${pct(bins.at(-1).to,digits)}</span></div>
    <div class="binValues" role="status"></div>
  </div>
  <div class="stats"><div class="statsColumn"><b>Net return</b><span>Worst</span><span>P5</span><span>Median</span><span>P95</span><span>Best</span><span>Loss rate</span></div>${pair.map(cell).join('')}</div>`;
  const buttons=[...body.querySelectorAll('[data-bin]')];
  function read(k){
    for(const button of buttons) button.classList.toggle('active',button===buttons[k]);
    body.querySelector('.binValues').innerHTML=`<span>${esc(band(k))}</span>`+
      pair.map((p,j)=>`<span>${dot(p)} <b>${fmt(bins[k].counts[j],0)}</b></span>`).join('');
  }
  buttons.forEach((button,k)=>{
    button.onpointerenter=()=>read(k);
    button.onclick=button.onfocus=()=>{
      for(const other of buttons) other.tabIndex=other===button?0:-1;
      read(k);
    };
    button.onkeydown=e=>{
      const i={Home:0,End:bins.length-1,ArrowRight:k+1,ArrowLeft:k-1}[e.key];
      if(!buttons[i]) return;
      e.preventDefault();
      buttons[i].focus();
    };
  });
  read(bins.findIndex(bin=>bin.counts.includes(peak)));
}

// The saved loss path includes pre-entry cash. A zero marks the first close
// at or above the preceding high. Keep unfinished spells explicitly open.
function underwater(losses){
  const spells=[];
  let spell=null;
  losses.forEach((loss,i)=>{
    if(loss<0){
      if(!spell) spell={peak:i-1,trough:i,depth:loss};
      if(loss<spell.depth){spell.depth=loss;spell.trough=i}
    } else if(spell){
      spells.push({...spell,end:i,open:false});
      spell=null;
    }
  });
  if(spell) spells.push({...spell,end:losses.length-1,open:true});
  return spells;
}

function mountRecoveries(root){
  const paths=losses.map(underwater);
  const section=document.createElement('article');
  section.id='recovery';
  root.append(section);
  tips.recovery=['Drawdown duration',`<p>Each portfolio has its own peaks. A decline starts at the last high before a loss and ends at the first close that regains that high. Depth is measured at the lowest close. An initial fee can put the first close below starting cash.</p>
    <p>Durations count trading intervals. An open bar ends at the final observation, so it shows only the time observed so far. Select any bar to inspect its trough on the timeline. The first available close is used for a pre-entry peak.</p>`];
  section.innerHTML=bar('Drawdown recovery '+infoButton('recovery','drawdown recovery'),
    '<select id="rankBy" aria-label="Rank drawdowns"><option value="depth">Deepest first</option><option value="time">Longest first</option></select>')+
    `<div class="recoveryKey sub"><span>Full run · Up to five per portfolio</span><span>Peak to trough</span><span>Back to peak</span><span>Still open</span></div><div id="spells"></div>`;
  const date=i=>i<0?'Initial cash':dateLabel(dates[i]);
  const duration=s=>s.end-s.peak;
  function paint(){
    const pair=[0,+$('baseline').value];
    const byDepth=$('rankBy').value==='depth';
    const rows=pair.map(p=>paths[p].slice().sort((a,b)=>byDepth?a.depth-b.depth:duration(b)-duration(a)).slice(0,5));
    const max=Math.max(1,...rows.flat().map(duration));
    const width=n=>100*n/max+'%';
    $('spells').innerHTML=pair.map((p,j)=>`<div><h3>${dot(p)}<small>${paths[p].length} ${paths[p].length===1?'decline':'declines'}</small></h3>
      ${rows[j].length?rows[j].map((s,k)=>`<button data-path="${j}" data-spell="${k}">
        <span><b>${pct(s.depth)}</b> ${date(s.peak)} → ${s.open?'Open':date(s.end)}</span>
        <strong>${duration(s)}${s.open?'+':''} sessions ${icon('right',14)}</strong>
        <span class="duration"><i style="width:${width(s.trough-s.peak)}"></i><i class="${s.open?'unfinished':''}" style="width:${width(s.end-s.trough)}"></i></span>
        <small>Trough ${date(s.trough)} · ${s.trough-s.peak} down · ${s.end-s.trough} ${s.open?'since trough':'to recover'}</small>
        </button>`).join(''):'<p class="sub">No closes below the running high.</p>'}</div>`).join('');
    $('spells').onclick=e=>{
      const button=e.target.closest('[data-spell]');
      if(!button) return;
      const {peak,end,trough}=rows[button.dataset.path][button.dataset.spell];
      timeline.custom(Math.max(0,peak),end,trough,pair[button.dataset.path]);
      location.hash='timeline';
    };
  }
  $('rankBy').onchange=paint;
  return paint;
}
