"use strict";

// Select the last *saved* close in each calendar month. Keep gaps null when
// either series is missing, even if an earlier close had a valid estimate.
function rollingMonths(dates, strategy, benchmark, years, partialMonths){
  const partial=new Set(partialMonths);
  const rows=new Map();
  for(let end=0;end<dates.length;end++){
    const month=dates[end].slice(0,7);
    if(dates[end+1]?.slice(0,7)===month) continue;
    const year=month.slice(0,4);
    if(!rows.has(year)) rows.set(year,Array(12).fill(null));
    const start=end-years*252;
    const gap=start<0 ? null : rollingGap(strategy[end],benchmark[end]);
    rows.get(year)[+month.slice(5)-1]={month,start,end,gap,partial:partial.has(month)};
  }
  return [...rows].reverse();
}

function createHeatmap(root,horizons,rolling,openWindow){
  const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const choices=horizons.map(n=>`<button value="${n}" ${last<252*n?'disabled':''}>${n}Y</button>`).join('');
  root.innerHTML=bar('<span id="heatTitle"></span>',
    `<div class="switch" id="heatHorizon" role="group" aria-label="Heatmap window">${choices}</div>`)+
    '<div id="heatBody"></div>';
  let years=1, benchmark;
  const body=$('heatBody');
  const buttons=$('heatHorizon').children;
  for(const button of buttons){
    button.onclick=()=>{
      years=+button.value;
      render();
    };
  }
  body.onclick=e=>{
    const cell=e.target.closest('button[data-month]');
    if(cell) openWindow(years,+cell.dataset.start,+cell.dataset.end);
  };
  body.onkeydown=e=>{
    const cell=e.target.closest('button[data-month]');
    if(!cell) return;
    const row=cell.closest('tr');
    const column=cell.parentElement.cellIndex;
    const adjacent=other=>other?.cells[column].querySelector('button');
    const next={
      ArrowLeft:cell.parentElement.previousElementSibling?.querySelector('button'),
      ArrowRight:cell.parentElement.nextElementSibling?.querySelector('button'),
      ArrowUp:adjacent(row.previousElementSibling), ArrowDown:adjacent(row.nextElementSibling),
      Home:row.querySelector('button'), End:[...row.querySelectorAll('button')].at(-1)
    }[e.key];
    if(next){
      e.preventDefault();
      next.focus();
    }
  };
  function cell(item){
    const flag=item?.partial?' data-partial':'';
    if(item?.gap==null) return `<td${flag} aria-label="Unavailable${flag?' · Partial month':''}"></td>`;
    const {month,start,end,gap}=item;
    const label=`${signed(gap)}${fmt(gap*100)}`;
    const title=esc(`${label} pp · ${names[0]} minus ${names[benchmark]} · ${rangeLabel(start,end)}${flag?' · Partial month':''}`);
    // The same saturation threshold across horizons and benchmarks keeps
    // colors comparable. The signed value always shows the uncapped gap.
    const hue=gap===0?'faint':gap>0?'green':'red';
    const tint=gap===0?100:Math.min(38,6+Math.abs(gap)*320);
    return `<td${flag}><button data-month="${esc(month)}" data-start="${start}" data-end="${end}"
      style="--tone:var(--${hue});--tint-strength:${tint}%" title="${title}" aria-label="Zoom to ${years}Y window · ${title}">${label}</button></td>`;
  }
  function render(){
    $('heatTitle').textContent='Rolling heatmap vs '+names[benchmark];
    for(const button of buttons) button.setAttribute('aria-pressed',+button.value===years && !button.disabled);
    if(last<252){
      body.innerHTML=note('A 1Y gap needs at least 253 saved closes. Longer windows need 757 or 1,261 closes.');
      return;
    }
    const offset=body.querySelector('.scroll')?.scrollLeft || 0;
    const paths=rolling(years);
    const rows=rollingMonths(dates,paths[0].growth,paths[benchmark].growth,years,data.partialMonths);
    const partial=rows.some(([,row])=>row.some(item=>item?.partial));
    const description=`${names[0]} minus ${names[benchmark]} · Annualized return gap in percentage points (pp)`;
    body.innerHTML=`<div class="heat-caption sub"><span>${description}</span>
      <span class="heat-scale">≤−10 <i></i> 0 <i></i> ≥+10 pp</span></div>
      <div class="scroll" role="region" tabindex="0" aria-label="Rolling gaps by ending month">
        <table aria-label="${years}Y rolling annualized return gaps in percentage points vs ${names[benchmark]}">
          <thead><tr><th scope="col">Year</th>${months.map(m=>`<th scope="col">${m}</th>`).join('')}</tr></thead>
          <tbody>${rows.map(([y,row])=>`<tr><th scope="row">${esc(y)}</th>${row.map(cell).join('')}</tr>`).join('')}</tbody>
        </table>
      </div>`+
      note(`Exploratory · Full run · Each window spans ${fmt(years*252,0)} returns through the month’s final saved close.
        Select a gap to zoom. Blank cells lack a complete window. Windows overlap.
        ${partial?'<span class="heat-key">Partial month</span>':''}`);
    body.querySelector('.scroll').scrollLeft=offset;
  }
  return b=>{
    if(benchmark===b) return;
    benchmark=b;
    render();
  };
}
