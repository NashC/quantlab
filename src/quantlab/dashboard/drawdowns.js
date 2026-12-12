"use strict";
// The episode boundaries and pass/fail evidence belong to the evaluator.
// Compare net paths on those same SPY dates, including a possible pre-entry peak.
function drawdownExplorer(root) {
  const episodes = diag?.episodes || [];
  if (!episodes.length) {
    root.innerHTML = panel('SPY drawdowns',note(diag
      ? 'SPY never fell 10% from a peak in this window. There are no qualifying declines to compare.'
      : 'This run has no saved episode diagnostics.'));
    return mountRecoveries(root);
  }
  const day = d => d === 'initial_cash' ? -1 : dates.indexOf(d);
  const mark = i => i < 0 ? 'Initial cash' : dateLabel(dates[i]);
  const value = (p,i) => i < 0 ? cash : wealth[p][i];
  const change = (p,a,b) => value(p,b) / value(p,a) - 1;
  const gap = x => pp(Math.abs(x) < 0.00005 ? 0 : x);
  const paths = episodes.map(event => ({
    event, peak:day(event.peak), trough:day(event.trough),
    end:event.recovery ? day(event.recovery) : last
  }));
  // Start at the largest SPY loss, independent of which path looks best for trend.
  let selected = paths.reduce((best,p,i) =>
    +p.event.loss[spy.portfolio] > +paths[best].event.loss[spy.portfolio] ? i : best, 0);
  let control;
  const comparison = ({event, peak, end}) => {
    const key = metrics.portfolios[control].portfolio;
    const bounce = event.recovered_gain || event.open_rebound;
    return {
      relief:control === 1 ? +event.relief : event.loss[key] - event.loss[trend.portfolio],
      missed:+event.missed_rebound[key],
      edge:change(0,peak,end) - change(control,peak,end),
      loss:[trend.portfolio,key].map(k=>-event.loss[k]),
      gain:[trend.portfolio,key].map(k=>+bounce[k]),
      total:[0,control].map(p=>change(p,peak,end))
    };
  };

  root.innerHTML = `<div class="split">
    <article class="chart">
      <div class="charthead">
        <h2>From the SPY peak</h2>
        <select aria-label="Choose a decline by its SPY trough" id="episode">
          ${paths.map(({trough},i)=>`<option value="${i}">Trough · ${mark(trough)}</option>`).join('')}
        </select>
      </div>
      <div class="legend">${names.map((_,i)=>`<span>${dot(i)}</span>`).join('')}</div>
      <div id="episodePlot" role="group" tabindex="0" aria-label="Net returns from the SPY peak. Use arrow keys to inspect sessions."></div>
      <div id="episodeDates" class="sub"></div>
      <a href="#timeline" id="traceEpisode">Open in timeline ${icon('right',15)}</a>
      <div id="episodeFills" class="sub"></div>
    </article>
    <article id="tradeoff">
      ${bar('Trade-off',`<div class="switch" role="group" aria-label="Compare trend against">
        <button data-control="1">vs SPY</button><button data-control="2">vs 80/20</button>
      </div>`)}
      <div id="legs" aria-live="polite"></div>
    </article>
  </div>
  <article>
    ${bar('SPY declines of 10% or more','<div id="episodeHighlights"></div>')}
    <div id="episodeTable"></div>
    <p class="note">Dates follow SPY for every portfolio. Relief measures how much better trend did during the fall.
      The rebound gap measures how far trend lagged after the trough. The full-period difference compares compounded returns.
      Open declines end at the last mark.</p>
  </article>`;

  const recoveries=mountRecoveries(root);
  const selector = $('episode');
  const plot = $('episodePlot');
  const switches = [...root.querySelectorAll('[data-control]')];
  function update() {
    control = +$('baseline').value;
    recoveries();
    selector.value = selected;
    const p = paths[selected];
    const result = comparison(p);
    const other = names[control];
    const endLabel = p.event.recovery ? 'SPY recovery' : 'Last mark';
    switches.forEach(b => b.setAttribute('aria-pressed',+b.dataset.control === control));
    $('episodeDates').innerHTML = `<span>Peak<b>${mark(p.peak)}</b></span>
      <span>SPY trough<b>${mark(p.trough)}</b></span>
      <span>${endLabel}<b>${mark(p.end)}</b></span>`;
    // Include fills at the peak. The holding from the last close earns no further return here.
    const trades = decisions.filter(d=>+d.traded_usd>0 &&
      (p.peak<0 || d.session>=dates[p.peak]) && d.session<dates[p.end]);
    const fills = $('episodeFills');
    fills.innerHTML=trades.length ? 'Inspect fills' : 'No trades between the peak and the final interval.';
    for(const d of trades){
      const button=document.createElement('button');
      button.textContent=`${dateLabel(d.session)} · ${d.previous} → ${d.target}`;
      button.onclick=()=>inspectDecision(d);
      fills.append(button);
    }
    const comparisons=paths.map(comparison);
    const highlights=$('episodeHighlights');
    highlights.replaceChildren();
    for(const [key,label] of [['relief','Largest relief'],['missed','Largest rebound gap']]){
      const i=comparisons.reduce((best,x,k)=>x[key]>comparisons[best][key]?k:best,0);
      const button=document.createElement('button');
      button.textContent=label+' '+gap(comparisons[i][key]);
      button.title=mark(paths[i].trough)+' vs '+other;
      button.onclick=()=>selectEpisode(i);
      highlights.append(button);
    }
    const leg = (title,delta,returns,lower=false) => {
      const helpful = lower ? -delta : delta;
      const tone = Math.abs(helpful) < 0.00005 ? '' : helpful > 0 ? 'good' : 'bad';
      return `<div><div><b>${title}</b><strong class="${tone}">${gap(delta)}</strong></div>
        <div class="sub">Trend ${pct(returns[0],2,true)} · ${other} ${pct(returns[1],2,true)}</div></div>`;
    };
    $('legs').innerHTML = leg('Drawdown relief',result.relief,result.loss)
      + leg(p.event.recovery ? 'Rebound gap' : 'Rebound gap to date',result.missed,result.gain,true)
      + leg('Full-period difference',result.edge,result.total)
      + `<p class="sub">${p.event.recovery ? 'Through SPY recovery' : 'Still open at the last mark'} ·
          ${p.end - Math.max(0,p.peak)} close-to-close intervals</p>`;
    $('episodeTable').innerHTML = table(
      ['SPY trough','Peak','Recovery',other+' at trough','Trend at trough','Relief vs '+other,'Rebound gap','Full difference'],
      paths.map((row,i)=>{
        const x = comparisons[i];
        return [`<button data-episode="${i}" aria-pressed="${i===selected}">${mark(row.trough)} ${icon('right',14)}</button>`,
          mark(row.peak), row.event.recovery ? mark(row.end) : 'Open',
          pct(x.loss[1]), pct(x.loss[0]), gap(x.relief), gap(x.missed), gap(x.edge)];
      }));
    draw();
  }

  $('traceEpisode').onclick=e=>{
    e.preventDefault();
    timeline.openRange('event'+selected);
  };
  selector.onchange = () => {
    selected = +selector.value;
    update();
  };
  switches.forEach(b=>b.onclick = () => {
    setBenchmark(+b.dataset.control);
  });
  $('episodeTable').onclick = event => {
    const button = event.target.closest('[data-episode]');
    if (!button) return;
    selectEpisode(+button.dataset.episode);
  };
  function selectEpisode(index) {
    selected = index;
    update();
    selector.focus({preventScroll:true});
    window.scrollTo(0,0);
  }

  function draw() {
    const w = plot.clientWidth, h = plot.clientHeight;
    if (!w || !h) return;
    const {peak,trough,end} = paths[selected];
    const values = wealth.map((_,p) =>
      Array.from({length:end-peak+1},(_,j)=>change(p,peak,peak+j)));
    const low = Math.min(...values.flat()), high = Math.max(...values.flat());
    const step = [0.02,0.03,0.04,0.05,0.06,0.08,0.1,0.2,0.5,1,2,5,10].find(s=>s*6>=high-low) || Math.ceil((high-low)/6);
    const min = Math.floor(low/step)*step, max = Math.ceil(high/step)*step;
    const left = 47, right = w-10, top = 30, base = h-35;
    const x = i => left + (i-peak)/(end-peak)*(right-left);
    const y = v => top + (max-v)/(max-min)*(base-top);
    const at = x(trough);
    const anchor = at < left+50 ? 'start' : at > right-50 ? 'end' : 'middle';
    let svg = `<rect x="${at}" y="${top}" width="${right-at}" height="${base-top}" fill="var(--tint)" opacity=".45"/>`;
    for (let tick=Math.round(min/step);tick<=Math.round(max/step);tick++) {
      const v = tick*step;
      svg += `<path d="M${left} ${y(v)}H${right}" stroke="var(--grid)" stroke-dasharray="${tick?'3 4':'none'}"/>
        <text x="${left-9}" y="${y(v)+4}" text-anchor="end">${pct(v,0)}</text>`;
    }
    svg += `<text x="${at}" y="17" text-anchor="${anchor}">SPY trough</text>
      <path d="M${at} 23V${base}" stroke="var(--muted)" stroke-dasharray="4 3"/>`;
    for (const p of [2,1,0]) {
      const line = values[p].map((v,j)=>x(peak+j).toFixed(2)+','+y(v).toFixed(2)).join(' ');
      svg += `<polyline points="${line}" stroke="${colors[p]}" fill="none" stroke-width="${p?1.6:2.4}" stroke-linejoin="round"/>
        <circle cx="${at}" cy="${y(values[p][trough-peak])}" r="4" fill="${colors[p]}" stroke="var(--panel)" stroke-width="1.5"/>`;
    }
    svg += holdingStrip(peak,end,x,h);
    plot.innerHTML = `<svg aria-hidden="true">${svg}<g id="episodeCursor"></g></svg>
      <div class="tooltip" id="episodeTip" aria-live="polite" hidden></div>`;
    let cursor = trough;
    const tip = $('episodeTip');
    function inspect(i) {
      cursor = Math.min(end,Math.max(peak,i));
      const pos = x(cursor);
      $('episodeCursor').innerHTML = `<path d="M${pos} ${top}V${h-3}" stroke="var(--text)" opacity=".5"/>`
        + values.map((path,p)=>`<circle cx="${pos}" cy="${y(path[cursor-peak])}" r="4" fill="${colors[p]}" stroke="var(--panel)" stroke-width="1.5"/>`).join('');
      tip.hidden = false;
      tip.innerHTML = `<b>${mark(cursor)}</b>` + values.map((path,p)=>
        `<div class="bar"><span>${dot(p)}</span>${pct(path[cursor-peak],2,true)}</div>`).join('')
        + `<div class="bar">After close<b>${held[cursor] || 'Cash'}</b></div>`;
      tip.style.left = Math.max(0,pos+tip.offsetWidth+12 > w ? pos-tip.offsetWidth-12 : pos+12)+'px';
    }
    function hide() {
      tip.hidden=true;
      $('episodeCursor').replaceChildren();
    }
    plot.onpointermove = plot.onpointerdown = e =>
      inspect(Math.round(peak+(e.clientX-plot.getBoundingClientRect().left-left)*(end-peak)/(right-left)));
    plot.onpointerleave = e => { if (e.pointerType!=='touch') hide(); };
    plot.onpointercancel = plot.onblur = hide;
    plot.onkeydown = e => {
      if (e.key==='Escape') return hide();
      const next = {Home:peak,End:end,ArrowLeft:cursor-1,ArrowRight:cursor+1}[e.key];
      if (next!==undefined) {
        e.preventDefault();
        inspect(next);
      }
    };
  }
  new ResizeObserver(draw).observe(plot);
  return update;
}
